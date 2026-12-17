from functools import wraps

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import OperationalError

from ..extensions import db, login_manager
from ..models import LoginSession, User
from ..services.auth import authenticate, can_sign_in, change_password, revoke_session, session_matches, valid_password
from ..services.login_limits import reserve_login_attempt

bp = Blueprint("auth", __name__)
REPLACED_MESSAGE = "Tài khoản của bạn đã được đăng nhập trên một thiết bị khác."


def mark_replaced_session(user):
    generation = session.get("login_generation")
    if user and user.is_active and session.get("login_token") and isinstance(generation, int):
        g.session_replaced = user.login_generation > generation


@login_manager.user_loader
def load_user(user_id):
    if not user_id.isdecimal():
        return None
    user = db.session.get(User, int(user_id))
    token = session.get("login_token")
    if user and can_sign_in(user):
        if session_matches(db.session.get(LoginSession, user.id), token):
            return user
        mark_replaced_session(user)
    return None


@bp.before_app_request
def enforce_classroom_mode():
    if request.endpoint in {"static", "dashboard.health"} or not current_user.is_authenticated:
        return None
    active = db.session.get(LoginSession, current_user.id)
    if current_user.role == "admin" and not current_user.is_super_admin and (
        current_user.organization_id is not None or not current_app.config["LEGACY_EMPLOYEE_MODE"]
    ) and (request.blueprint in {"admin", "attendance", "history", "faces", "kiosk"} or request.endpoint == "dashboard.api"):
        abort(403)
    if active.classroom_day is None or request.endpoint in {
        "classroom.station", "classroom.mark", "classroom.station_status", "classroom.unlock", "auth.status",
    }:
        return None
    if request.path.startswith(("/api/", "/classroom/faces/", "/classroom/station/status", "/classroom/station/mark")):
        return jsonify(error={"code": "CLASSROOM_LOCKED", "message": "Máy đang ở chế độ điểm danh."}), 403
    return redirect(url_for("classroom.station"), code=303)


@login_manager.unauthorized_handler
def unauthorized():
    replaced = getattr(g, "session_replaced", False)
    if request.path.startswith(("/api/", "/classroom/faces/", "/classroom/station/status", "/classroom/station/mark")):
        code = "SESSION_REPLACED" if replaced else "SESSION_INVALID"
        message = REPLACED_MESSAGE if replaced else "Phiên đăng nhập không hợp lệ."
        return jsonify(error={"code": code, "message": message}), 401
    reason = "replaced" if replaced else "session"
    return redirect(url_for("auth.login", reason=reason))


@bp.after_app_request
def protect_response(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
        "form-action 'self'; img-src 'self' data:; media-src 'self' blob:"
    )
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.endpoint and request.endpoint != "static" and request.endpoint != "dashboard.health":
        response.headers["Cache-Control"] = "no-store"
    return response


def require_account(role=None):
    def decorate(view):
        @login_required
        @wraps(view)
        def protected(*args, **kwargs):
            if current_user.must_change_password:
                if request.path.startswith(("/api/", "/classroom/faces/", "/classroom/station/status", "/classroom/station/mark")):
                    return jsonify(error={"code": "PASSWORD_CHANGE_REQUIRED"}), 403
                return redirect(url_for("auth.password"))
            if role and current_user.role != role:
                if request.path.startswith(("/api/", "/classroom/faces/", "/classroom/station/status", "/classroom/station/mark")):
                    return jsonify(error={"code": "FORBIDDEN"}), 403
                abort(403)
            return view(*args, **kwargs)
        return protected
    return decorate


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        try:
            retry_after = reserve_login_attempt(username[:80], request.remote_addr or "unknown")
            if retry_after is not None:
                return render_template("login.html", error="Bạn đã thử quá nhiều lần. Vui lòng chờ rồi thử lại."), 429, {
                    "Retry-After": str(retry_after)
                }
            result = authenticate(username, password) if len(username) <= 80 and len(password) <= 128 else None
        except OperationalError:
            db.session.rollback()
            return render_template("login.html", error="Không thể truy cập cơ sở dữ liệu. Hãy thử lại."), 503
        if not result:
            return render_template("login.html", error="Tên đăng nhập hoặc mật khẩu không hợp lệ."), 401
        user, token, generation = result
        session.clear()
        if not login_user(user, remember=False):
            return redirect(url_for("auth.login", reason="session"), code=303)
        session["login_token"] = token
        session["login_generation"] = generation
        endpoint = "auth.password" if user.must_change_password else "dashboard.index"
        return redirect(url_for(endpoint), code=303)
    reason = request.args.get("reason")
    return render_template("login.html", expired=reason == "session",
                           replaced_message=REPLACED_MESSAGE if reason == "replaced" else None)


@bp.route("/account/password", methods=["GET", "POST"])
@login_required
def password():
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        if not valid_password(new) or new != request.form.get("confirm_password") or new == current:
            return render_template("password.html", error="Mật khẩu mới phải khác mật khẩu cũ, có 12–128 ký tự và khớp xác nhận."), 400

        if len(current) > 128 or not change_password(current_user.id, session.get("login_token"), current, new):
            return render_template("password.html", error="Mật khẩu hiện tại không đúng hoặc phiên đã thay đổi."), 400
        logout_user()
        session.clear()
        flash("Đã đổi mật khẩu. Vui lòng đăng nhập lại.")
        return redirect(url_for("auth.login"), code=303)
    return render_template("password.html")


@bp.post("/logout")
def logout():
    if current_user.is_authenticated:
        revoke_session(current_user.id, session.get("login_token"))
        logout_user()
    session.clear()
    flash("Bạn đã đăng xuất.")
    return redirect(url_for("auth.login"), code=303)


@bp.get("/api/session/status")
@login_required
def status():
    return jsonify(ok=True)

