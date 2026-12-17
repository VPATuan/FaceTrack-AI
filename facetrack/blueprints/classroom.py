from datetime import date, time, timezone
from functools import partial
from hashlib import sha256
from io import BytesIO
from time import monotonic, perf_counter
from uuid import UUID, uuid4

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user
from flask_wtf.csrf import generate_csrf
from openpyxl import Workbook
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import defer
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash

from ..ai.enrollment import check_consistency
from ..ai.recognition import ENROLLMENT_SAMPLES, MAX_IMAGE_BYTES, MODEL_ID, PIPELINE_VERSION, FaceError
from ..extensions import db
from ..models import ClassroomDay, ClassroomMark, ClassroomSettings, LoginSession, Organization, Student, User
from ..services import classroom as school
from ..services.accounts import audit, employee_search_key, require_locked_admin
from ..services.analytics import Period, month_period, parse_period
from ..services.attendance import PROOF_MAX_AGE_SECONDS, business_timezone
from ..services.auth import lock_users, session_matches, token_digest
from ..services.enrollment import MAX_BATCH_FRAMES, MAX_CAPTURE_ATTEMPTS, SAMPLE_TARGET, save_student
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
        fields = student_fields()
        if fields is None:
            return render_template("classroom_student_form.html", student=student, entered=request.form,
                                   error="Hãy nhập MSSV, họ tên và lớp hợp lệ."), 400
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


@bp.post("/faces/automatic/<uuid:key>")
@require_account("admin")
def begin_automatic_enrollment(key):
    actor = manager_id()
    owner = (actor, g.organization.id, token_digest(session["login_token"]))
    fields = student_fields()
    if fields is None:
        return failure("INVALID_STUDENT", "Hãy nhập họ tên, MSSV và lớp hợp lệ.", 400)
    if request.form.get("kiosk_consent") != "yes":
        return failure("CONSENT_REQUIRED", "Cần xác nhận sự đồng ý của sinh viên.", 400)
    store = current_app.extensions["automatic_enrollment"]
    draft = store.get(key, owner)
    if draft is None:
        if student_code_exists(owner[1], fields["code"]):
            return failure("DUPLICATE_STUDENT", "MSSV đã tồn tại trong đơn vị.", 409)
        db.session.rollback()
        draft = store.start(key, owner, fields)
    if draft is None:
        return failure("ENROLLMENT_BUSY", "Đã có lượt đăng ký hoặc máy chủ đang bận.", 409)
    db.session.rollback()
    with draft.state_lock:
        return enrollment_progress(draft)


def automatic_enrollment_owner():
    return (current_user.id, g.organization.id, token_digest(session["login_token"]))


def enrollment_progress(draft, **details):
    if not draft.complete and (draft.closed or monotonic() >= draft.deadline):
        return failure("ENROLLMENT_EXPIRED", "Lượt đăng ký đã hết hạn. Hãy bắt đầu lại.", 410)
    accepted_count = SAMPLE_TARGET if draft.complete else len(draft.samples)
    return jsonify(accepted_count=accepted_count, accepted=accepted_count, saved=draft.complete,
                   target=SAMPLE_TARGET, processed_count=draft.processed, rejected_counts=dict(draft.rejected),
                   max_attempts=MAX_CAPTURE_ATTEMPTS, batch_limit=MAX_BATCH_FRAMES,
                   interval_ms=current_app.config["AUTO_ENROLL_INTERVAL_MS"], **details)


def student_fields():
    fields = {field: request.form.get(field, "").strip() for field in ("code", "name", "class_name")}
    fields["code"] = fields["code"].upper()
    if all(1 <= len(fields[field]) <= limit for field, limit in (("code", 40), ("name", 160), ("class_name", 100))):
        return fields
    return None


def student_code_exists(organization_id, code):
    return db.session.scalar(select(Student.id).where(
        Student.organization_id == organization_id, Student.code == code, Student.deleted_at_utc.is_(None),
    )) is not None


@bp.route("/faces/automatic/<uuid:key>/frame", methods=["POST", "DELETE"])
@require_account("admin")
def automatic_enrollment_frame(key):
    store = current_app.extensions["automatic_enrollment"]
    draft = store.get(key, automatic_enrollment_owner())
    if draft is None:
        return failure("ENROLLMENT_EXPIRED", "Không tìm thấy lượt đăng ký đang hoạt động.", 410)
    if request.method == "DELETE":
        manager_id()
        db.session.rollback()
        if not store.remove(key, draft, preserve_complete=True):
            return enrollment_progress(draft)
        return jsonify(cancelled=True)

    sequence = request.form.get("sequence", type=int)
    batch_id = request.form.get("batch_id")
    images = request.files.getlist("images" if batch_id else "image")
    limit = MAX_BATCH_FRAMES if batch_id else 1
    try:
        if batch_id:
            batch_id = UUID(batch_id)
    except ValueError:
        return failure("INVALID_BATCH", "Mã nhóm ảnh không hợp lệ.", 400)
    if not 1 <= len(images) <= limit or sequence is None or not 1 <= sequence <= SAMPLE_TARGET:
        return failure("INVALID_FRAME", "Số ảnh hoặc số thứ tự không hợp lệ.", 400)
    if not draft.frame_lock.acquire(blocking=False):
        return failure("FRAME_BUSY", "Đang kiểm tra nhóm ảnh trước.", 503)
    try:
        with draft.state_lock:
            if batch_id and draft.last_batch and draft.last_batch[0] == batch_id:
                return enrollment_progress(draft, **draft.last_batch[1])
            if draft.closed or draft.complete or sequence <= len(draft.samples) or monotonic() >= draft.deadline:
                return enrollment_progress(draft)
            if sequence != len(draft.samples) + 1 or sequence + len(images) - 1 > SAMPLE_TARGET:
                return failure("FRAME_SEQUENCE", "Số thứ tự ảnh không khớp.", 409)
            if draft.processed + len(images) > MAX_CAPTURE_ATTEMPTS:
                return failure("CAPTURE_LIMIT", "Đã chạm giới hạn thử ảnh. Hãy kiểm tra camera trước khi bắt đầu lại.", 422)
            now = monotonic()
            if not batch_id and now < draft.next_frame_at:
                return failure("FRAME_TOO_FAST", "Hãy chờ trước khi gửi ảnh tiếp theo.", 429)
            draft.next_frame_at = now + current_app.config["AUTO_ENROLL_INTERVAL_MS"] / 1000

        db.session.rollback()
        recognition = recognition_service()
        if batch_id:
            outcomes, timings = run_ai(recognition.automatic_samples, [image.stream for image in images],
                                       draft.fingerprints)
        else:
            outcomes = [run_ai(recognition.automatic_sample, images[0].stream)]
            timings = {}
        with draft.state_lock:
            if draft.closed or monotonic() >= draft.deadline:
                return enrollment_progress(draft)
            manager_id()
            draft.processed += len(outcomes)
            accepted_indexes, hint = accept_enrollment_samples(draft, outcomes, batch=bool(batch_id))
            if len(draft.samples) == SAMPLE_TARGET:
                started = perf_counter()
                save_student(key, draft)
                timings["save_ms"] = (perf_counter() - started) * 1000
                draft.complete = True
                draft.clear()
            details = {"accepted_indexes": accepted_indexes, "hint": hint, "timings": timings} if batch_id else {}
            if batch_id:
                draft.last_batch = (batch_id, details)
            return enrollment_progress(draft, **details)
    except FaceError as error:
        if (batch_id and error.code == "FACE_CHANGED") or (error.status not in (413, 422) and error.code != "AI_BUSY"):
            store.remove(key, draft)
        raise
    except IntegrityError:
        db.session.rollback()
        store.remove(key, draft)
        return failure("ENROLLMENT_CONFLICT", "Không lưu được hồ sơ. Hãy kiểm tra MSSV trùng và thử lại.", 409)
    except SQLAlchemyError:
        db.session.rollback()
        store.remove(key, draft)
        return failure("ENROLLMENT_STORAGE_UNAVAILABLE", "Chưa thể lưu hồ sơ. Hãy thử lại.", 503)
    except Exception:
        db.session.rollback()
        store.remove(key, draft)
        raise
    finally:
        draft.frame_lock.release()


def accept_enrollment_samples(draft, outcomes, *, batch):
    accepted_indexes = []
    hint = None
    for index, outcome in enumerate(outcomes):
        try:
            if isinstance(outcome, FaceError):
                raise outcome
            vector, fingerprint = outcome
            check_consistency(vector, fingerprint, draft.samples, draft.fingerprints)
        except FaceError as error:
            if not batch or error.code == "FACE_CHANGED" or error.status not in (413, 422):
                raise
            draft.rejected[error.code] += 1
            hint = str(error)
            continue
        draft.samples.append(vector)
        draft.fingerprints.add(fingerprint)
        accepted_indexes.append(index)
    return accepted_indexes, hint


@bp.route("/attendance", methods=["GET", "POST"])
@require_account("admin")
def start():
    if request.method == "GET":
        classes = db.session.scalars(select(Student.class_name).where(
            Student.organization_id == g.organization.id, Student.active.is_(True), Student.deleted_at_utc.is_(None),
        ).distinct().order_by(Student.class_name)).all()
        return render_template("classroom_start.html", times=school.schedule(g.organization.id),
                               today=school.local_now().date(), classes=classes)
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
    class_name = request.form.get("station_class", "").strip()
    if class_name and not db.session.scalar(select(ClassroomMark.id).join(Student).where(
        ClassroomMark.organization_id == g.organization.id, ClassroomMark.day == day.day,
        ClassroomMark.class_name == class_name, Student.class_name == class_name,
        Student.active.is_(True), Student.deleted_at_utc.is_(None),
    ).limit(1)):
        db.session.rollback()
        flash("Lớp không có sinh viên đủ điều kiện trong buổi điểm danh.", "danger")
        return redirect(url_for("classroom.start"), code=303)
    scope = [g.organization.id, day.day.isoformat(), class_name]
    db.session.get(LoginSession, actor).classroom_day = day.day
    db.session.commit()
    session["station_scope"] = scope
    return redirect(url_for("classroom.station"), code=303)


def station_day():
    active = db.session.get(LoginSession, current_user.id)
    return active.classroom_day


def station_class(day):
    scope = session.get("station_scope", [])
    if len(scope) == 3 and scope[:2] == [g.organization.id, day.isoformat()]:
        return scope[2] or None
    return None


def station_page(day, **context):
    return render_template("classroom_station.html", day=day, station_class=station_class(day), **context)


def station_open(school_day, now):
    return school_day is not None and school_day.day == now.date() and now < school.end_at(school_day)


@bp.get("/station")
@require_account("admin")
def station():
    day = station_day()
    if day is None:
        return redirect(url_for("classroom.start"))
    return station_page(day)


@bp.get("/station/status")
@require_account("admin")
def station_status():
    day = station_day()
    if day is None:
        return failure("STATION_REQUIRED", "Máy chưa vào chế độ điểm danh.", 403)
    school_day = db.session.get(ClassroomDay, (g.organization.id, day))
    now = school.local_now()
    class_name = station_class(day)
    query = select(ClassroomMark).join(Student).where(
        ClassroomMark.organization_id == g.organization.id, ClassroomMark.day == day,
        ClassroomMark.marked_at.is_not(None), Student.deleted_at_utc.is_(None),
    )
    if class_name is not None:
        query = query.where(ClassroomMark.class_name == class_name, Student.class_name == class_name)
    rows = db.session.scalars(query.order_by(ClassroomMark.marked_at.desc())).all()
    opened = station_open(school_day, now)
    remaining = max(0, int((school.end_at(school_day) - now).total_seconds() * 1000)) if opened else 0
    return jsonify(open=opened, csrf=generate_csrf(), remaining_ms=remaining,
                   people=[{"code": mark.code, "name": mark.name, "stamp": mark.marked_at.isoformat()} for mark in rows])


@bp.post("/station/mark")
@require_account("admin")
def mark():
    day = station_day()
    if day is None:
        return failure("STATION_CLOSED", "Phiên điểm danh chưa mở hoặc đã kết thúc.", 409)
    with current_app.extensions["station_scans"].acquire(station_owner(day)) as scan:
        if scan is None:
            return failure("FRAME_BUSY", "Trạm đang xử lý khung hình khác.", 503)
        scan.reset()
        scan.last_request = monotonic()
        return recognize_station_frame()


def station_owner(day):
    return (current_user.id, token_digest(session["login_token"]), g.organization.id, day)


@bp.post("/station/auto-mark")
@require_account("admin")
def auto_mark():
    day = station_day()
    school_day = db.session.get(ClassroomDay, (g.organization.id, day)) if day else None
    if not station_open(school_day, school.local_now()):
        return failure("STATION_CLOSED", "Phiên điểm danh chưa mở hoặc đã kết thúc.", 409)
    if not station_class(day):
        return failure("STATION_CLASS_REQUIRED", "Hãy mở trạm cho một lớp trước khi bật tự động.", 403)
    try:
        stream_id = str(UUID(request.form.get("stream", "")))
    except ValueError:
        return failure("INVALID_STREAM", "Mã lượt quét không hợp lệ.", 400)
    sequence = request.form.get("sequence", type=int)
    if sequence is None or not 1 <= sequence <= 2**31 - 1:
        return failure("FRAME_SEQUENCE", "Số thứ tự khung hình không hợp lệ.", 400)

    store = current_app.extensions["station_scans"]
    with store.acquire(station_owner(day)) as scan:
        if scan is None:
            return failure("FRAME_BUSY", "Trạm đang xử lý khung hình khác.", 503)
        now = monotonic()
        if now < scan.cooldown_until:
            return jsonify(state="COOLDOWN", wait_ms=int((scan.cooldown_until - now) * 1000))
        if (now - scan.last_request) * 1000 < current_app.config["STATION_INTERVAL_MS"]:
            return failure("FRAME_TOO_FAST", "Hãy chờ trước khi gửi khung tiếp theo.", 429)
        scan.last_request = now
        scan.begin(stream_id, sequence)
        try:
            response, status = recognize_station_frame(scan)
        except Exception:
            scan.reset()
            raise
        if status >= 400:
            scan.reset()
        return response, status


def recognize_station_frame(scan=None):
    actor = current_user.id
    token = session.get("login_token")
    day = station_day()
    organization_id = g.organization.id
    school_day = db.session.get(ClassroomDay, (organization_id, day)) if day else None
    if not station_open(school_day, school.local_now()):
        return failure("STATION_CLOSED", "Phiên điểm danh chưa mở hoặc đã kết thúc.", 409)
    class_name = station_class(day)
    if scan is None:
        wait = reserve_attempts(((f"station:manager:{actor}", 30), (f"station:ip:{request.remote_addr}", 60)), 60)
        if wait is not None:
            response, status = failure("RATE_LIMIT", "Quá nhiều lượt thử. Vui lòng thử lại sau.", 429)
            response.headers["Retry-After"] = str(wait)
            return response, status
    images = request.files.getlist("image")
    if len(images) != 1:
        return failure("IMAGE_REQUIRED", "Cần đúng một ảnh.", 400)
    stream = images[0].stream
    digest = None
    if scan is not None:
        payload = stream.read(MAX_IMAGE_BYTES + 1)
        if len(payload) > MAX_IMAGE_BYTES:
            return failure("IMAGE_TOO_LARGE", "Ảnh vượt quá giới hạn dung lượng.", 413)
        digest = sha256(payload).digest()
        stream.seek(0)
    before = monotonic()
    references = school.gallery(organization_id, day, references=True, class_name=class_name)
    db.session.rollback()
    if not references:
        raise FaceError("UNKNOWN_FACE", "Buổi này chưa có mẫu đủ điều kiện.")
    gallery = [(item[0], item[2]) for item in references]
    identify = recognition_service().identify
    if scan is not None:
        identify = partial(identify, quality=True)
    student_id, similarity = run_ai(identify, stream, gallery)

    user = lock_users(actor).get(actor)
    active = db.session.get(LoginSession, actor)
    if not user or not user.is_active or user.role != "admin" or user.must_change_password or not session_matches(active, token):
        return unauthorized()
    now = school.local_now()
    school_day = db.session.get(ClassroomDay, (organization_id, day))
    if active.organization_id != organization_id or active.classroom_day != day or not station_open(school_day, now):
        return failure("STATION_CLOSED", "Phiên điểm danh đã kết thúc.", 409)
    revisions = [item[:2] for item in references]
    if monotonic() - before > PROOF_MAX_AGE_SECONDS or school.gallery(organization_id, day, class_name=class_name) != revisions:
        return failure("PROOF_EXPIRED", "Danh sách đã thay đổi hoặc lượt quét đã hết hạn. Hãy thử lại.", 409)
    if scan is not None:
        confirmed = scan.observe((student_id, dict(revisions).get(student_id)), digest, monotonic())
        required = current_app.config["STATION_CONFIRM_FRAMES"]
        if confirmed < required:
            return jsonify(state="VERIFYING" if confirmed > 1 else "FACE_DETECTED", confirmed=confirmed,
                           required=required), 202

    record = school.student_mark(organization_id, day, student_id)
    saved = school.mark_once(record, now)
    response = jsonify(name=record.name, code=record.code, similarity=similarity, stamp=record.marked_at.isoformat(),
                       message=school.mark_status(record, school_day, now) if saved else "Đã điểm danh trước đó.",
                       state="SUCCESS" if saved else "ALREADY_CHECKED_IN")
    db.session.commit()
    if scan is not None:
        scan.reset()
        scan.cooldown_until = monotonic() + current_app.config["STATION_COOLDOWN_MS"] / 1000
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
        return station_page(day, error="Quá nhiều lần thử. Hãy chờ rồi thử lại."), 429
    if len(password) > 128 or not check_password_hash(password_hash, password):
        return station_page(day, error="Mật khẩu không chính xác."), 401
    user = lock_users(actor).get(actor)
    active = db.session.get(LoginSession, actor)
    if (not user or not user.is_active or user.password_hash != password_hash or user.role != "admin"
            or user.must_change_password or not session_matches(active, session.get("login_token"))):
        return unauthorized()
    active.classroom_day = None
    db.session.commit()
    session.pop("station_scope", None)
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
