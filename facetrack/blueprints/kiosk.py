from datetime import timedelta
from secrets import token_urlsafe
from time import monotonic
from uuid import UUID

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user
from flask_wtf.csrf import generate_csrf
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError, OperationalError
from werkzeug.exceptions import RequestEntityTooLarge

from ..ai.recognition import MODEL_ID, PIPELINE_VERSION, FaceError
from ..extensions import db
from ..models import AttendanceRequest, Employee, FaceProfile, KioskDevice, User
from ..services import attendance as rules
from ..services.accounts import audit, employee_fields, require_locked_admin
from ..services.auth import lock_users, token_digest
from ..services.face_profiles import recognition_service
from ..services.login_limits import reserve_attempts
from .attendance import attendance_error, database_error, image_too_large
from .auth import require_account
from .faces import failure, run_ai

bp = Blueprint("kiosk", __name__)
COOKIE = "facetrack_kiosk"
bp.register_error_handler(rules.AttendanceError, attendance_error)
bp.register_error_handler(OperationalError, database_error)
bp.register_error_handler(RequestEntityTooLarge, image_too_large)


@bp.before_request
def legacy_only():
    if not current_app.config["LEGACY_EMPLOYEE_MODE"]:
        abort(404)


def device_digest():
    token = request.cookies.get(COOKIE, "")
    return token_digest(token) if len(token) == 43 and token.isascii() else None


def authorized_device(digest):
    if digest is None:
        return None
    return db.session.scalar(select(KioskDevice).where(
        KioskDevice.token_digest == digest, KioskDevice.revoked_at.is_(None),
        KioskDevice.expires_at > rules.utc_now(),
    ))


def rate_limit(buckets, window):
    wait = reserve_attempts(buckets, window)
    if wait is None:
        return None
    response, status = failure("KIOSK_RATE_LIMIT", "Quá nhiều yêu cầu. Vui lòng thử lại sau.", 429)
    response.headers["Retry-After"] = str(wait)
    return response, status


@bp.get("/kiosk")
def index():
    device = authorized_device(device_digest())
    return render_template("kiosk.html", device=device), 200, {"Cache-Control": "no-store"}


@bp.get("/api/kiosk/status")
def status():
    active = authorized_device(device_digest()) is not None
    response = jsonify(active=True, csrf=generate_csrf()) if active else jsonify(active=False)
    return response, 200 if active else 401, {"Cache-Control": "no-store"}


@bp.post("/kiosk/activate")
def activate():
    limited = rate_limit(((f"kiosk:pair:{request.remote_addr}", 8),), 300)
    if limited is not None:
        return limited
    code = request.form.get("code", "").strip()
    if len(code) != 32 or not code.isascii():
        return invalid_code()
    lock_users()
    device = db.session.scalar(select(KioskDevice).where(
        KioskDevice.pairing_digest == token_digest(code), KioskDevice.revoked_at.is_(None),
        KioskDevice.pairing_expires_at > rules.utc_now(),
    ).with_for_update())
    if device is None:
        db.session.rollback()
        return invalid_code()
    token = token_urlsafe(32)
    device.pairing_digest = None
    device.token_digest = token_digest(token)
    db.session.commit()
    response = redirect(url_for("kiosk.index"), code=303)
    response.set_cookie(COOKIE, token, httponly=True, samesite="Strict",
                        secure=current_app.config["SESSION_COOKIE_SECURE"], max_age=30 * 86400)
    response.headers["Cache-Control"] = "no-store"
    return response


def invalid_code():
    return render_template("kiosk.html", device=None, activation_error="Mã không hợp lệ hoặc đã hết hạn."), 403, {
        "Cache-Control": "no-store",
    }


def gallery(day, *, embeddings):
    columns = [FaceProfile.employee_id, FaceProfile.revision_id]
    if embeddings:
        columns.append(FaceProfile.embedding_blob)
    return db.session.execute(select(*columns)
        .join(Employee, Employee.id == FaceProfile.employee_id)
        .outerjoin(User, Employee.user_id == User.id)
        .where(FaceProfile.kiosk_consent_at_utc.is_not(None), FaceProfile.model_id == MODEL_ID,
               FaceProfile.pipeline_version == PIPELINE_VERSION, Employee.kiosk_enabled.is_(True),
               or_(Employee.user_id.is_(None), User.is_active.is_(True)), Employee.start_date <= day,
               or_(Employee.end_date.is_(None), Employee.end_date >= day))
        .order_by(FaceProfile.employee_id)).all()


@bp.post('/api/kiosk/<any("check-in","check-out"):action>')
def record(action):
    digest = device_digest()
    device = authorized_device(digest)
    if device is None:
        return failure("KIOSK_UNAUTHORIZED", "Thiết bị chưa được cấp quyền hoặc quyền đã hết hạn.", 401)
    raw_key = request.headers.get("Idempotency-Key", "")
    try:
        if len(raw_key) != 36:
            raise ValueError
        key = UUID(raw_key)
    except ValueError:
        return failure("REQUEST_KEY_REQUIRED", "Yêu cầu cần mã thao tác hợp lệ.", 400)
    device_id = device.id
    limited = rate_limit((
        (f"kiosk:device:{device_id}", 20),
        (f"kiosk:ip:{request.remote_addr}", 60),
    ), 60)
    if limited is not None:
        return limited
    images = request.files.getlist("image")
    if len(images) != 1:
        return failure("IMAGE_REQUIRED", "Hãy gửi đúng một ảnh.", 400)

    started = monotonic()
    day = rules.utc_now().astimezone(rules.business_timezone()).date()
    references = gallery(day, embeddings=True)
    db.session.rollback()
    if not references:
        raise FaceError("UNKNOWN_FACE", "Chưa có mẫu được phép sử dụng tại Kiosk.")
    employee_id, similarity = run_ai(recognition_service().identify, images[0].stream,
                                     [(row[0], row[2]) for row in references])

    lock_users()
    if authorized_device(digest) is None:
        db.session.rollback()
        return failure("KIOSK_UNAUTHORIZED", "Quyền thiết bị đã bị thu hồi hoặc hết hạn.", 401)
    stamp = rules.utc_now()
    if monotonic() - started > rules.PROOF_MAX_AGE_SECONDS or stamp.astimezone(rules.business_timezone()).date() != day:
        raise rules.AttendanceError("FACE_PROOF_EXPIRED", "Lượt nhận diện đã hết hạn. Hãy chụp lại.")
    if gallery(day, embeddings=False) != [row[:2] for row in references]:
        raise rules.AttendanceError("PROFILE_CHANGED", "Danh sách mẫu đã thay đổi. Hãy chụp lại.")
    employee = db.session.get(Employee, employee_id)
    receipt = db.session.get(AttendanceRequest, (employee_id, key))
    label = "Check-in" if action == "check-in" else "Check-out"
    if receipt is not None:
        if receipt.action != action or receipt.session_digest != digest:
            raise rules.AttendanceError("REQUEST_KEY_CONFLICT", "Mã yêu cầu đã được dùng cho thao tác hoặc thiết bị khác.")
        return result(employee, receipt.recorded_at_utc, f"{label} đã được ghi.", 200)
    state = rules.today_state(employee, stamp)
    blocked = state.blocked(action)
    if blocked:
        raise blocked
    rules.write_attendance(state, action, stamp, key, digest, similarity)
    response = result(employee, stamp, f"Đã ghi {label}.", 201)
    db.session.commit()
    return response


def result(employee, stamp, message, status_code):
    return jsonify(name=employee.display_name, employee_code=employee.employee_code,
                   recorded_at_utc=stamp.isoformat(), message=message), status_code, {"Cache-Control": "no-store"}


@bp.get("/administration/kiosk")
@require_account("admin")
def manage():
    return management_page()


def management_page(code=None):
    devices = db.session.scalars(select(KioskDevice).order_by(KioskDevice.id.desc())).all()
    employees = db.session.scalars(select(Employee).where(Employee.user_id.is_(None))
                                   .order_by(Employee.display_name)).all()
    return render_template("kiosk_admin.html", devices=devices, employees=employees, code=code,
                           now=rules.utc_now()), 200, {"Cache-Control": "no-store"}


@bp.post("/administration/kiosk/devices")
@require_account("admin")
def create_device():
    label = request.form.get("label", "").strip()
    if not 1 <= len(label) <= 80:
        abort(400, "Tên thiết bị không hợp lệ.")
    actor = current_user.id
    require_locked_admin(actor, session.get("login_token"))
    code = token_urlsafe(24)
    now = rules.utc_now()
    device = KioskDevice(label=label, pairing_digest=token_digest(code),
                         pairing_expires_at=now + timedelta(minutes=10),
                         expires_at=now + timedelta(days=30))
    db.session.add(device)
    db.session.flush()
    audit(actor, device.id, "kiosk_device_issued", target_type="kiosk")
    db.session.commit()
    return management_page(code)


@bp.post("/administration/kiosk/devices/<int:device_id>/revoke")
@require_account("admin")
def revoke_device(device_id):
    actor = current_user.id
    require_locked_admin(actor, session.get("login_token"))
    device = db.get_or_404(KioskDevice, device_id)
    if device.revoked_at is None:
        device.revoked_at = rules.utc_now()
        device.token_digest = device.pairing_digest = None
        audit(actor, device.id, "kiosk_device_revoked", target_type="kiosk")
    db.session.commit()
    return redirect(url_for("kiosk.manage"), code=303)


@bp.post("/administration/kiosk/employees")
@require_account("admin")
def create_employee():
    actor = current_user.id
    try:
        fields = employee_fields(request.form)
        if not fields.get("department"):
            raise ValueError("Hãy nhập phòng ban.")
        require_locked_admin(actor, session.get("login_token"))
        employee = Employee(**fields)
        db.session.add(employee)
        db.session.flush()
        audit(actor, employee.id, "kiosk_employee_created", target_type="employee")
        employee_id = employee.id
        db.session.commit()
        return redirect(url_for("faces.enrollment_page", employee_id=employee_id), code=303)
    except (IntegrityError, ValueError) as error:
        db.session.rollback()
        flash("Mã nhân viên đã tồn tại." if isinstance(error, IntegrityError) else str(error), "danger")
        return redirect(url_for("kiosk.manage"), code=303)


@bp.post("/administration/kiosk/employees/<int:employee_id>/status")
@require_account("admin")
def employee_status(employee_id):
    actor = current_user.id
    require_locked_admin(actor, session.get("login_token"))
    employee = db.get_or_404(Employee, employee_id)
    if employee.user_id is not None:
        abort(404)
    enabled = request.form.get("enabled") == "yes"
    if employee.kiosk_enabled != enabled:
        employee.kiosk_enabled = enabled
        audit(actor, employee.id, "kiosk_employee_enabled" if enabled else "kiosk_employee_disabled",
              target_type="employee")
    db.session.commit()
    return redirect(url_for("kiosk.manage"), code=303)
