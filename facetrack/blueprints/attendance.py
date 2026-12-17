from sqlite3 import SQLITE_BUSY, SQLITE_LOCKED
from datetime import timezone
from time import monotonic
from uuid import UUID

from flask import Blueprint, jsonify, render_template, request, session
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from werkzeug.exceptions import RequestEntityTooLarge

from ..ai.recognition import MODEL_ID, PIPELINE_VERSION, SIMILARITY_THRESHOLD
from ..extensions import db
from ..models import AttendanceRequest, Employee, FaceProfile
from ..services import attendance as rules
from ..services.auth import lock_users, token_digest
from ..services.face_profiles import employee_for_user
from .auth import require_account, unauthorized
from .faces import attempt_limit, checked_face_session, failure, match_request_face

bp = Blueprint("attendance", __name__)


@bp.errorhandler(rules.AttendanceError)
def attendance_error(error):
    db.session.rollback()
    return failure(error.code, str(error), error.status)


@bp.errorhandler(OperationalError)
def database_error(error):
    db.session.rollback()
    code = getattr(error.orig, "sqlite_errorcode", 0)
    if (code & 255) not in {SQLITE_BUSY, SQLITE_LOCKED}:
        raise error
    response, status = failure("ATTENDANCE_BUSY", "Hệ thống đang bận. Hãy thử lại cùng thao tác.", 503)
    response.headers["Retry-After"] = "1"
    return response, status


@bp.errorhandler(RequestEntityTooLarge)
def image_too_large(_error):
    return failure("IMAGE_TOO_LARGE", "Yêu cầu ảnh vượt quá giới hạn dung lượng.", 413)


@bp.get("/attendance")
@require_account("employee")
def index():
    employee = db.session.scalar(select(Employee).where(Employee.user_id == current_user.id))
    profile = db.session.get(FaceProfile, employee.id) if employee else None
    enrolled = bool(profile and (profile.model_id, profile.pipeline_version) == (MODEL_ID, PIPELINE_VERSION))
    summary = rules.today_state(employee).summary() if employee else None
    return render_template("attendance.html", employee=employee, enrolled=enrolled, summary=summary)


@bp.get("/api/attendance/today")
@require_account("employee")
def today():
    return jsonify(rules.today_state(employee_for_user(current_user.id)).summary())


def replay_response(receipt, employee, action, digest):
    if receipt.action != action or receipt.session_digest != digest:
        raise rules.AttendanceError("REQUEST_KEY_CONFLICT", "Mã yêu cầu đã được dùng cho thao tác hoặc phiên khác.")
    state = rules.today_state(employee)
    return receipt_response(receipt, state.summary(), 200)


def receipt_response(receipt, summary, status):
    work_date = receipt.recorded_at_utc.astimezone(rules.business_timezone()).date()
    label = "Check-in" if receipt.action == "check-in" else "Check-out"
    return jsonify(
        action=receipt.action, work_date=work_date.isoformat(), recorded_at_utc=receipt.recorded_at_utc.isoformat(),
        verified=True, similarity=receipt.similarity, threshold=SIMILARITY_THRESHOLD, today=summary,
        message=f"Đã ghi {label}." if status == 201 else f"{label} này đã được ghi trước đó.",
    ), status


@bp.post('/api/attendance/<any("check-in","check-out"):action>')
@require_account("employee")
def record(action):
    raw_key = request.headers.get("Idempotency-Key", "")
    try:
        if len(raw_key) != 36:
            raise ValueError
        key = UUID(raw_key)
    except ValueError:
        return failure("REQUEST_KEY_REQUIRED", "Yêu cầu cần Idempotency-Key là UUID hợp lệ.", 400)

    user_id = current_user.id
    token = session.get("login_token")
    digest = token_digest(token)
    employee = employee_for_user(user_id)
    receipt = db.session.get(AttendanceRequest, (employee.id, key))
    if receipt:
        user = lock_users(user_id).get(user_id)
        employee = checked_face_session(user, user_id, token)
        if employee is None:
            return unauthorized()
        receipt = db.session.get(AttendanceRequest, (employee.id, key))
        if receipt is not None:
            return replay_response(receipt, employee, action, digest)

    preflight = rules.today_state(employee)
    blocked = preflight.blocked(action)
    if blocked:
        raise blocked
    limited = attempt_limit(user_id)
    if limited is not None:
        return limited

    started = monotonic()
    match = match_request_face(user_id)
    user = lock_users(user_id).get(user_id)
    employee = checked_face_session(user, user_id, token, match)
    if employee is None:
        return unauthorized()
    receipt = db.session.get(AttendanceRequest, (employee.id, key))
    if receipt:
        return replay_response(receipt, employee, action, digest)
    if not match.verified:
        return jsonify(verified=False, similarity=match.similarity, threshold=SIMILARITY_THRESHOLD,
                       error={"code": "FACE_MISMATCH", "message": "Khuôn mặt không khớp với tài khoản."}), 422

    stamp = rules.utc_now().astimezone(timezone.utc)
    state = rules.today_state(employee, stamp)
    if monotonic() - started > rules.PROOF_MAX_AGE_SECONDS or state.day != preflight.day:
        raise rules.AttendanceError("FACE_PROOF_EXPIRED", "Lượt xác minh đã hết hạn. Hãy chụp lại.")
    blocked = state.blocked(action)
    if blocked:
        raise blocked

    receipt = rules.write_attendance(state, action, stamp, key, digest, match.similarity)
    response = receipt_response(receipt, state.summary(), 201)
    db.session.commit()
    return response
