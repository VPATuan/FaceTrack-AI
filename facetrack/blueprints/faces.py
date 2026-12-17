from dataclasses import dataclass
from uuid import UUID

from flask import Blueprint, abort, current_app, jsonify, render_template, request, session
from flask_login import current_user
from werkzeug.exceptions import RequestEntityTooLarge

from ..ai.recognition import ENROLLMENT_SAMPLES, MODEL_ID, PIPELINE_VERSION, SIMILARITY_THRESHOLD, FaceError
from ..extensions import db
from ..models import Employee, FaceProfile, LoginSession
from ..services.accounts import audit, require_locked_admin
from ..services.auth import lock_users, session_matches
from ..services.face_profiles import employee_for_user, recognition_service, save_profile
from ..services.login_limits import reserve_attempts
from .auth import mark_replaced_session, require_account, unauthorized

bp = Blueprint("faces", __name__)


def failure(code, message, status):
    return jsonify(error={"code": code, "message": message}), status


@bp.app_errorhandler(FaceError)
def face_error(error):
    return failure(error.code, str(error), error.status)


@bp.errorhandler(RequestEntityTooLarge)
def request_too_large(_error):
    return failure("IMAGE_TOO_LARGE", "Yêu cầu ảnh vượt quá giới hạn dung lượng.", 413)


def attempt_limit(user_id):
    retry_after = reserve_attempts((
        (f"face:ip:{request.remote_addr or 'unknown'}", current_app.config["FACE_IP_LIMIT"]),
        (f"face:user:{user_id}", current_app.config["FACE_USER_LIMIT"]),
    ), 60)
    if retry_after is not None:
        response, status = failure("FACE_RATE_LIMIT", "Đã thử quá nhiều lần. Vui lòng thử lại sau.", 429)
        response.headers["Retry-After"] = str(retry_after)
        return response, status
    return None


def run_ai(operation, *args):
    try:
        return operation(*args)
    except FaceError:
        raise
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        current_app.logger.error("Face inference failed (%s)", type(error).__name__)
        raise FaceError("AI_UNAVAILABLE", "Mô hình khuôn mặt chưa sẵn sàng. Hãy báo quản trị viên.", 503) from error


@bp.post("/api/attendance/verify-face")
@require_account("employee")
def verify():
    user_id = current_user.id
    limited = attempt_limit(user_id)
    if limited is not None:
        return limited
    match = match_request_face(user_id)
    if recheck_face_session(user_id, session.get("login_token"), match) is None:
        return unauthorized()
    return jsonify(verified=match.verified, similarity=match.similarity, threshold=SIMILARITY_THRESHOLD,
                   message="Xác minh thành công." if match.verified else "Khuôn mặt không khớp với tài khoản này."), 200 if match.verified else 422


@dataclass(frozen=True)
class FaceMatch:
    employee_id: int
    revision: UUID
    verified: bool
    similarity: float


def match_request_face(user_id):
    employee = employee_for_user(user_id)
    profile = db.session.get(FaceProfile, employee.id)
    if not profile or (profile.model_id, profile.pipeline_version) != (MODEL_ID, PIPELINE_VERSION):
        raise FaceError("PROFILE_REQUIRED", "Bạn cần được Admin đăng ký mẫu khuôn mặt.", 409)

    images = request.files.getlist("image")
    if len(images) != 1:
        raise FaceError("IMAGE_REQUIRED", "Hãy gửi đúng một ảnh.", 400)
    employee_id, revision, reference = employee.id, profile.revision_id, profile.embedding_blob
    db.session.rollback()
    matched, similarity = run_ai(recognition_service().verify, images[0].stream, reference)
    return FaceMatch(employee_id, revision, matched, similarity)


def recheck_face_session(user_id, token, match):
    user = lock_users(user_id).get(user_id)
    return checked_face_session(user, user_id, token, match)


def checked_face_session(user, user_id, token, match=None):
    if not user or not user.is_active or not session_matches(
        db.session.get(LoginSession, user_id), token
    ):
        mark_replaced_session(user)
        return None
    if user.role != "employee" or user.must_change_password:
        abort(403)
    if match is None:
        return employee_for_user(user_id)
    current_profile = db.session.get(FaceProfile, match.employee_id)
    current_employee = db.session.get(Employee, match.employee_id)
    if not current_employee or current_employee.user_id != user_id or not current_profile or current_profile.revision_id != match.revision:
        raise FaceError("PROFILE_CHANGED", "Mẫu khuôn mặt đã thay đổi. Hãy chụp lại.", 409)
    return current_employee


@bp.get("/administration/employees/<int:employee_id>/face")
@require_account("admin")
def enrollment_page(employee_id):
    employee = db.get_or_404(Employee, employee_id)
    profile = db.session.get(FaceProfile, employee.id)
    return render_template("face_enrollment.html", employee=employee, profile=profile, sample_count=ENROLLMENT_SAMPLES)


@bp.route("/api/admin/employees/<int:employee_id>/face-profile", methods=["POST", "DELETE"])
@require_account("admin")
def face_profile(employee_id):
    actor_id = current_user.id
    employee = db.get_or_404(Employee, employee_id)
    target_id = employee.user_id
    profile = db.session.get(FaceProfile, employee_id)
    revision = profile.revision_id if profile else None
    token = session.get("login_token")
    if request.method == "DELETE":
        require_locked_admin(actor_id, token, target_id)
        if db.session.get(Employee, employee_id) is None:
            abort(404)
        current_profile = db.session.get(FaceProfile, employee_id)
        if current_profile:
            db.session.delete(current_profile)
            audit(actor_id, target_id or employee_id, "face_profile_revoked",
                  target_type="user" if target_id is not None else "employee")
        db.session.commit()
        return jsonify(ok=True)

    limited = attempt_limit(actor_id)
    if limited is not None:
        return limited
    images = request.files.getlist("images")
    kiosk_consent = request.form.get("kiosk_consent") == "yes"
    if target_id is None and not kiosk_consent:
        return failure("CONSENT_REQUIRED", "Cần xác nhận sự đồng ý trước khi lưu mẫu cho Kiosk.", 400)
    if len(images) != ENROLLMENT_SAMPLES:
        return failure("SAMPLE_COUNT", f"Cần đúng {ENROLLMENT_SAMPLES} ảnh để đăng ký.", 400)
    db.session.rollback()
    vector = run_ai(recognition_service().enroll, [image.stream for image in images])

    target = require_locked_admin(actor_id, token, target_id)
    employee = db.session.get(Employee, employee_id)
    if employee is None or employee.user_id != target_id or (
        target_id is not None and (target is None or not target.is_active)
    ):
        return failure("EMPLOYEE_CHANGED", "Tài khoản nhân viên không còn hoạt động.", 409)
    current_profile = db.session.get(FaceProfile, employee_id)
    if (current_profile.revision_id if current_profile else None) != revision:
        return failure("PROFILE_CHANGED", "Mẫu đã thay đổi trong lúc xử lý. Hãy tải lại trang.", 409)
    save_profile(employee, actor_id, vector, len(images), kiosk_consent=kiosk_consent)
    db.session.commit()
    return jsonify(ok=True, samples=len(images)), 201
