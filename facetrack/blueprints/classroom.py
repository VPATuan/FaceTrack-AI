from datetime import date, time, timezone
from io import BytesIO
from time import monotonic
from uuid import uuid4

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user
from flask_wtf.csrf import generate_csrf
from openpyxl import Workbook
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import defer
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash

from ..ai.recognition import ENROLLMENT_SAMPLES, MODEL_ID, PIPELINE_VERSION, FaceError
from ..extensions import db
from ..models import ClassroomDay, ClassroomMark, ClassroomSettings, LoginSession, Organization, Student, User
from ..services import classroom as school
from ..services.accounts import audit, employee_search_key, require_locked_admin
from ..services.analytics import Period, month_period, parse_period
from ..services.attendance import PROOF_MAX_AGE_SECONDS, business_timezone
from ..services.auth import lock_users, session_matches
from ..services.face_profiles import recognition_service
from ..services.login_limits import reserve_attempts, reserve_login_attempt
from .attendance import database_error, image_too_large
from .auth import require_account, unauthorized
from .faces import attempt_limit, failure, run_ai

bp = Blueprint("classroom", __name__, url_prefix="/classroom")
bp.register_error_handler(OperationalError, database_error)
bp.register_error_handler(RequestEntityTooLarge, image_too_large)


@bp.before_request
def resolve_organization():
    if not current_user.is_authenticated or current_user.role != "admin":
        return
    active = db.session.get(LoginSession, current_user.id)
    organization_id = active.organization_id if current_user.is_super_admin else current_user.organization_id
    if organization_id is None or active.organization_id != organization_id:
        abort(403)
    g.organization = db.get_or_404(Organization, organization_id)


def scoped_student(student_id, *, trash=False, include_deleted=False):
    query = select(Student).where(Student.organization_id == g.organization.id, Student.id == student_id)
    if not include_deleted:
        query = query.where(Student.deleted_at_utc.is_not(None) if trash else Student.deleted_at_utc.is_(None))
    student = db.session.scalar(query)
    if student is None:
        abort(404)
    return student


def manager_id():
    actor = current_user.id
    require_locked_admin(actor, session.get("login_token"))
    if db.session.get(LoginSession, actor).organization_id != g.organization.id:
        abort(409)
    return actor


@bp.get("/")
@bp.get("/reports", endpoint="reports")
@require_account("admin")
def overview():
    now = school.local_now()
    today = Period(now.date(), now.date())
    month = month_period(now.date())
    year = Period(now.date().replace(month=1, day=1), now.date().replace(month=12, day=31))
    all_rows = db.session.execute(school.report_rows(g.organization.id, year)).all()
    today_rows = [(mark, day) for mark, day in all_rows if day.day == today.start]
    month_rows = [(mark, day) for mark, day in all_rows if month.start <= day.day <= month.end]
    counts, daily, _, rate = school.totals(today_rows, month_rows, now)
    _, _, monthly, _ = school.totals((), all_rows, now)
    live_students = select(func.count()).select_from(Student).where(
        Student.organization_id == g.organization.id, Student.deleted_at_utc.is_(None),
    )
    total = db.session.scalar(live_students)
    registered = db.session.scalar(live_students.where(Student.face_reference.is_not(None)))
    return render_template("classroom_overview.html", total=total, registered=registered, counts=counts,
                           rate=rate, daily=daily, monthly=monthly, opened=bool(db.session.get(ClassroomDay, (g.organization.id, now.date()))))


@bp.get("/students")
@require_account("admin")
def students():
    trash = request.args.get("view") == "trash"
    visible = Student.deleted_at_utc.is_not(None) if trash else Student.deleted_at_utc.is_(None)
    scoped = (Student.organization_id == g.organization.id, visible)
    query = (select(Student, User.username_normalized).outerjoin(User, User.id == Student.deleted_by_user_id)
             .where(*scoped).options(defer(Student.face_reference)))
    q = request.args.get("q", "").strip()[:160]
    class_name = request.args.get("class", "").strip()[:100]
    if q:
        key = employee_search_key(q)
        if not key:
            abort(400)
        query = query.where(or_(func.employee_search_key(Student.name).contains(key, autoescape=True),
                                func.employee_search_key(Student.code).contains(key, autoescape=True)))
    if class_name:
        query = query.where(Student.class_name == class_name)
    page = max(1, min(request.args.get("page", 1, type=int), 100000))
    ordering = (Student.deleted_at_utc.desc(), Student.id) if trash else (Student.class_name, Student.name, Student.id)
    rows = db.session.execute(query.order_by(*ordering).offset((page - 1) * 30).limit(31)).all()
    classes = db.session.scalars(select(Student.class_name).where(*scoped).distinct().order_by(Student.class_name)).all()
    return render_template("classroom_students.html", rows=rows[:30], classes=classes, q=q, trash=trash,
                           zone=business_timezone(), class_name=class_name, page=page, has_next=len(rows) > 30)


@bp.route("/students/new", methods=["GET", "POST"], defaults={"student_id": None})
@bp.route("/students/<int:student_id>/edit", methods=["GET", "POST"])
@require_account("admin")
def student_form(student_id):
    student = scoped_student(student_id) if student_id is not None else None
    if request.method == "POST":
        fields = {field: request.form.get(field, "").strip() for field in ("code", "name", "class_name")}
        if any(not 1 <= len(fields[field]) <= limit for field, limit in (("code", 40), ("name", 160), ("class_name", 100))):
            return render_template("classroom_student_form.html", student=student, entered=request.form,
                                   error="Hãy nhập MSSV, họ tên và lớp hợp lệ."), 400
        fields["code"] = fields["code"].upper()
        actor = manager_id()
        if student_id is None:
            student = Student(organization_id=g.organization.id, registered_on=school.local_now().date(), active=True)
            db.session.add(student)
        else:
            student = scoped_student(student_id)
            student.active = request.form.get("active") == "on"
        for field, value in fields.items():
            setattr(student, field, value)
        try:
            db.session.flush()
            identity = student.id
            school.add_to_open_roster(student, school.local_now())
            audit(actor, identity, "student_created" if student_id is None else "student_updated", target_type="student")
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return render_template("classroom_student_form.html", student=student if student_id else None,
                                   entered=request.form, error="MSSV đã tồn tại."), 409
        return redirect(url_for("classroom.enroll", student_id=identity) if student_id is None
                        else url_for("classroom.students"), code=303)
    return render_template("classroom_student_form.html", student=student)


@bp.post("/students/<int:student_id>/delete")
@require_account("admin")
def delete_student(student_id):
    actor = manager_id()
    student = scoped_student(student_id)
    student.deleted_at_utc = school.local_now().astimezone(timezone.utc)
    student.deleted_by_user_id = actor
    if student.face_revision is not None:
        student.face_revision = uuid4()
    audit(actor, student_id, "student_soft_deleted", target_type="student")
    db.session.commit()
    flash("Đã chuyển sinh viên vào Thùng rác.", "success")
    return redirect(url_for("classroom.students"), code=303)


@bp.post("/students/<int:student_id>/restore")
@require_account("admin")
def restore_student(student_id):
    actor = manager_id()
    student = scoped_student(student_id, trash=True)
    conflict = db.session.scalar(select(Student.id).where(
        Student.organization_id == student.organization_id, Student.code == student.code,
        Student.deleted_at_utc.is_(None),
    ))
    if conflict is not None:
        flash("MSSV đang được dùng. Hãy đổi MSSV của hồ sơ đang sử dụng trước khi khôi phục.", "danger")
    else:
        student.deleted_at_utc = student.deleted_by_user_id = None
        school.add_to_open_roster(student, school.local_now())
        audit(actor, student_id, "student_restored", target_type="student")
        db.session.commit()
        flash("Đã khôi phục hồ sơ và mẫu khuôn mặt.", "success")
    return redirect(url_for("classroom.students", view="trash"), code=303)


@bp.route("/students/<int:student_id>/purge", methods=["GET", "POST"])
@require_account("admin")
def purge_student(student_id):
    student = scoped_student(student_id, trash=True)
    if request.method == "GET":
        return render_template("classroom_student_purge.html", student=student)
    code = request.form.get("code", "").strip()
    if code != student.code:
        return render_template("classroom_student_purge.html", student=student, error="MSSV xác nhận không khớp."), 400
    password = request.form.get("password", "")
    username, password_hash = current_user.username_normalized, current_user.password_hash
    wait = reserve_login_attempt(username, request.remote_addr or "unknown")
    if wait is not None:
        return render_template("classroom_student_purge.html", student=student, error="Quá nhiều lần thử. Hãy chờ rồi thử lại."), 429, {
            "Retry-After": str(wait),
        }
    if len(password) > 128 or not check_password_hash(password_hash, password):
        return render_template("classroom_student_purge.html", student=student, error="Mật khẩu không chính xác."), 401
    actor = manager_id()
    if db.session.get(User, actor).password_hash != password_hash:
        return unauthorized()
    student = scoped_student(student_id, trash=True)
    if code != student.code:
        return render_template("classroom_student_purge.html", student=student, error="MSSV đã thay đổi."), 409
    if db.engine.dialect.name == "sqlite":
        db.session.execute(text("PRAGMA secure_delete=ON"))
    db.session.execute(update(ClassroomMark).where(
        ClassroomMark.organization_id == student.organization_id, ClassroomMark.student_id == student.id,
    ).values(student_id=None, name=None, code=None))
    db.session.delete(student)
    audit(actor, student_id, "student_purged", target_type="student")
    db.session.commit()
    flash("Đã xóa vĩnh viễn hồ sơ và mẫu khuôn mặt. Lịch sử đã được gỡ định danh.", "success")
    return redirect(url_for("classroom.students", view="trash"), code=303)


@bp.get("/students/<int:student_id>/face")
@require_account("admin")
def enroll(student_id):
    student = scoped_student(student_id)
    return render_template("classroom_enroll.html", student=student, sample_count=ENROLLMENT_SAMPLES)


@bp.route("/faces/<int:student_id>", methods=["POST", "DELETE"])
@require_account("admin")
def profile(student_id):
    actor = current_user.id
    student = scoped_student(student_id)
    if request.method == "DELETE":
        manager_id()
        student = scoped_student(student_id)
        student.face_reference = student.face_revision = student.consent_at = None
        student.face_model = student.face_pipeline = None
        audit(actor, student.id, "student_face_revoked", target_type="student")
        db.session.commit()
        return jsonify(ok=True)
    limited = attempt_limit(actor)
    if limited is not None:
        return limited
    if request.form.get("kiosk_consent") != "yes":
        return failure("CONSENT_REQUIRED", "Cần xác nhận sự đồng ý của sinh viên.", 400)
    images = request.files.getlist("images")
    if len(images) != ENROLLMENT_SAMPLES:
        return failure("SAMPLE_COUNT", f"Cần đúng {ENROLLMENT_SAMPLES} ảnh.", 400)
    revision = student.face_revision
    db.session.rollback()
    vector = run_ai(recognition_service().enroll, [image.stream for image in images])
    manager_id()
    student = scoped_student(student_id)
    if not student.active or student.face_revision != revision:
        return failure("PROFILE_CHANGED", "Hồ sơ đã thay đổi hoặc bị vô hiệu hóa.", 409)
    student.face_reference, student.face_revision = vector, uuid4()
    student.face_model, student.face_pipeline = MODEL_ID, PIPELINE_VERSION
    student.consent_at = school.local_now().astimezone(timezone.utc)
    audit(actor, student.id, "student_face_saved", target_type="student")
    db.session.commit()
    return jsonify(ok=True, samples=len(images)), 201


@bp.route("/attendance", methods=["GET", "POST"])
@require_account("admin")
def start():
    if request.method == "GET":
        return render_template("classroom_start.html", times=school.schedule(g.organization.id), today=school.local_now().date())
    actor = manager_id()
    now = school.local_now()
    day = db.session.get(ClassroomDay, (g.organization.id, now.date()))
    if day is None:
        starts, ends = school.schedule(g.organization.id)
        if now.time() >= ends:
            flash("Đã qua giờ kết thúc. Hãy kiểm tra cài đặt.", "danger")
            return redirect(url_for("classroom.start"), code=303)
        roster = db.session.scalars(select(Student).where(Student.organization_id == g.organization.id,
                                    Student.active.is_(True), Student.deleted_at_utc.is_(None))).all()
        if not roster:
            flash("Cần đăng ký ít nhất một sinh viên đang hoạt động.", "danger")
            return redirect(url_for("classroom.students"), code=303)
        day = ClassroomDay(organization_id=g.organization.id, day=now.date(), starts=starts, ends=ends)
        db.session.add(day)
        db.session.flush()
        db.session.add_all(ClassroomMark(organization_id=g.organization.id, day=day.day, student_id=student.id, code=student.code,
                                         name=student.name, class_name=student.class_name) for student in roster)
    if now >= school.end_at(day):
        flash("Phiên điểm danh hôm nay đã kết thúc.", "danger")
        return redirect(url_for("classroom.start"), code=303)
    db.session.get(LoginSession, actor).classroom_day = day.day
    db.session.commit()
    return redirect(url_for("classroom.station"), code=303)


def station_day():
    active = db.session.get(LoginSession, current_user.id)
    return active.classroom_day


@bp.get("/station")
@require_account("admin")
def station():
    day = station_day()
    if day is None:
        return redirect(url_for("classroom.start"))
    return render_template("classroom_station.html", day=day)


@bp.get("/station/status")
@require_account("admin")
def station_status():
    day = station_day()
    if day is None:
        return failure("STATION_REQUIRED", "Máy chưa vào chế độ điểm danh.", 403)
    school_day = db.session.get(ClassroomDay, (g.organization.id, day))
    now = school.local_now()
    rows = db.session.scalars(select(ClassroomMark).join(Student).where(
                              ClassroomMark.organization_id == g.organization.id, ClassroomMark.day == day,
                              ClassroomMark.marked_at.is_not(None), Student.deleted_at_utc.is_(None))
                              .order_by(ClassroomMark.marked_at.desc())).all()
    return jsonify(open=day == now.date() and now < school.end_at(school_day), csrf=generate_csrf(),
                   people=[{"code": mark.code, "name": mark.name, "stamp": mark.marked_at.isoformat()} for mark in rows])


@bp.post("/station/mark")
@require_account("admin")
def mark():
    actor = current_user.id
    token = session.get("login_token")
    day = station_day()
    now = school.local_now()
    if day is None or day != now.date() or now >= school.end_at(db.session.get(ClassroomDay, (g.organization.id, day))):
        return failure("STATION_CLOSED", "Phiên điểm danh chưa mở hoặc đã kết thúc.", 409)
    wait = reserve_attempts(((f"station:manager:{actor}", 30), (f"station:ip:{request.remote_addr}", 60)), 60)
    if wait is not None:
        response, status = failure("RATE_LIMIT", "Quá nhiều lượt thử. Vui lòng thử lại sau.", 429)
        response.headers["Retry-After"] = str(wait)
        return response, status
    images = request.files.getlist("image")
    if len(images) != 1:
        return failure("IMAGE_REQUIRED", "Cần đúng một ảnh.", 400)
    before = monotonic()
    references = school.gallery(g.organization.id, day, references=True)
    db.session.rollback()
    if not references:
        raise FaceError("UNKNOWN_FACE", "Buổi này chưa có mẫu đủ điều kiện.")
    student_id, similarity = run_ai(recognition_service().identify, images[0].stream,
                                    [(item[0], item[2]) for item in references])
    user = lock_users(actor).get(actor)
    active = db.session.get(LoginSession, actor)
    if not user or not user.is_active or user.role != "admin" or user.must_change_password or not session_matches(active, token):
        return unauthorized()
    now = school.local_now()
    school_day = db.session.get(ClassroomDay, (g.organization.id, day))
    if active.organization_id != g.organization.id or active.classroom_day != day or day != now.date() or now >= school.end_at(school_day):
        return failure("STATION_CLOSED", "Phiên điểm danh đã kết thúc.", 409)
    if monotonic() - before > PROOF_MAX_AGE_SECONDS or school.gallery(g.organization.id, day) != [item[:2] for item in references]:
        return failure("PROOF_EXPIRED", "Danh sách đã thay đổi hoặc lượt quét đã hết hạn. Hãy thử lại.", 409)
    record = school.student_mark(g.organization.id, day, student_id)
    saved = record.marked_at is None
    if saved:
        record.marked_at = now.astimezone(timezone.utc)
    response = jsonify(name=record.name, code=record.code, similarity=similarity, stamp=record.marked_at.isoformat(),
                       message=school.mark_status(record, school_day, now) if saved else "Đã điểm danh trước đó.")
    db.session.commit()
    return response, 201 if saved else 200


@bp.post("/station/unlock")
@require_account("admin")
def unlock():
    actor = current_user.id
    day = station_day()
    if day is None:
        return redirect(url_for("classroom.overview"), code=303)
    password = request.form.get("password", "")
    username, password_hash = current_user.username_normalized, current_user.password_hash
    wait = reserve_login_attempt(username, request.remote_addr or "unknown")
    if wait is not None:
        return render_template("classroom_station.html", day=day, error="Quá nhiều lần thử. Hãy chờ rồi thử lại."), 429
    if len(password) > 128 or not check_password_hash(password_hash, password):
        return render_template("classroom_station.html", day=day, error="Mật khẩu không chính xác."), 401
    user = lock_users(actor).get(actor)
    active = db.session.get(LoginSession, actor)
    if (not user or not user.is_active or user.password_hash != password_hash or user.role != "admin"
            or user.must_change_password or not session_matches(active, session.get("login_token"))):
        return unauthorized()
    active.classroom_day = None
    db.session.commit()
    return redirect(url_for("classroom.overview"), code=303)


@bp.route("/settings", methods=["GET", "POST"])
@require_account("admin")
def settings():
    if request.method == "POST":
        try:
            starts, ends = (time.fromisoformat(request.form.get(key, "")) for key in ("starts", "ends"))
            if starts.tzinfo or ends.tzinfo or starts >= ends:
                raise ValueError
        except ValueError:
            flash("Giờ kết thúc phải sau giờ bắt đầu trong cùng ngày.", "danger")
        else:
            manager_id()
            db.session.merge(ClassroomSettings(organization_id=g.organization.id, starts=starts, ends=ends))
            db.session.commit()
            flash("Đã lưu giờ cho lần mở điểm danh tiếp theo.", "success")
        return redirect(url_for("classroom.settings"), code=303)
    return render_template("classroom_settings.html", times=school.schedule(g.organization.id))


def history_query():
    now = school.local_now()
    try:
        day_filter = request.args.get("on", "")
        if day_filter:
            day = date.fromisoformat(day_filter)
            period = Period(day, day)
        else:
            period, _ = parse_period({key: request.args[key] for key in ("month",) if request.args.get(key)}, now.date())
        raw_id = request.args.get("student_id", "")
        student_id = int(raw_id) if raw_id else None
        if student_id is not None and not 0 < student_id < 2**63:
            raise ValueError
    except ValueError:
        abort(400, "Bộ lọc lịch sử không hợp lệ.")
    class_name = request.args.get("class", "")[:100]
    if student_id is not None:
        scoped_student(student_id, include_deleted=True)
    return now, school.report_rows(g.organization.id, period, class_name, student_id)


@bp.get("/history")
@require_account("admin")
def history():
    now, query = history_query()
    page = max(1, min(request.args.get("page", 1, type=int), 100000))
    rows = db.session.execute(query.offset((page - 1) * 50).limit(51)).all()
    classes = db.session.scalars(select(ClassroomMark.class_name).where(ClassroomMark.organization_id == g.organization.id).distinct().order_by(ClassroomMark.class_name)).all()
    students = db.session.execute(select(Student.id, Student.code, Student.name).where(Student.organization_id == g.organization.id).order_by(Student.name)).all()
    return render_template("classroom_history.html", rows=rows[:50], classes=classes, students=students,
                           now=now, mark_status=school.mark_status, page=page, has_next=len(rows) > 50)


@bp.get("/history.xlsx")
@require_account("admin")
def export():
    now, query = history_query()
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Điểm danh")
    sheet.append(["Ngày", "MSSV", "Họ tên", "Lớp", "Giờ điểm danh", "Trạng thái"])
    from openpyxl.cell import WriteOnlyCell

    for mark, day in db.session.execute(query.execution_options(yield_per=200)):
        text_cells = [WriteOnlyCell(sheet, value=value) for value in (mark.code, mark.name or "Đã gỡ định danh", mark.class_name)]
        for cell in text_cells:
            cell.data_type = "s"
        stamp = mark.marked_at.astimezone(business_timezone()).strftime("%H:%M:%S") if mark.marked_at else ""
        sheet.append([mark.day.isoformat(), *text_cells, stamp, school.mark_status(mark, day, now)])
    buffer = BytesIO()
    book.save(buffer)
    buffer.seek(0)
    return send_file(buffer, download_name="diem-danh.xlsx", as_attachment=True,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
