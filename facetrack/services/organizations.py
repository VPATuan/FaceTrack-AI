from flask import abort
from werkzeug.security import generate_password_hash

from ..extensions import db
from ..models import LoginSession, Organization, User
from .accounts import audit, invalidate_session, require_locked_admin
from .auth import normalize_username, valid_password, valid_username


def super_write(actor_id, token, target_id=None):
    target = require_locked_admin(actor_id, token, target_id)
    if not db.session.get(User, actor_id).is_super_admin:
        abort(403)
    if target_id is not None and (target is None or target.role != "admin" or target.is_super_admin):
        abort(404)
    return target


def account_fields(data):
    username = normalize_username(data.get("username", ""))
    name = data.get("display_name", "").strip()
    try:
        organization_id = int(data.get("organization_id", ""))
    except ValueError:
        raise ValueError("Hãy chọn đơn vị đã tạo.") from None
    if not valid_username(username) or not 1 <= len(name) <= 160:
        raise ValueError("Tên đăng nhập hoặc họ tên không hợp lệ.")
    if not 1 <= organization_id < 2**63 or db.session.get(Organization, organization_id) is None:
        raise ValueError("Hãy chọn đơn vị đã tạo.")
    return username, name, organization_id


def password_hash(data):
    password = data.get("password", "")
    if (not valid_password(password) or not any(char.isalpha() for char in password)
            or not any(char.isdigit() for char in password) or not any(not char.isalnum() and not char.isspace() for char in password)):
        raise ValueError("Mật khẩu cần 12–128 ký tự, có chữ, số và ký tự đặc biệt.")
    if password != data.get("confirm_password", ""):
        raise ValueError("Hai mật khẩu chưa khớp.")
    return generate_password_hash(password)


def create_account(actor, token, data):
    digest = password_hash(data)
    super_write(actor, token)
    username, name, org = account_fields(data)
    user = User(username_normalized=username, display_name=name, organization_id=org,
                password_hash=digest, role="admin", is_active=data.get("active") == "on",
                must_change_password=data.get("must_change_password") == "on")
    db.session.add(user)
    db.session.flush()
    audit(actor, user.id, "manager_created")


def update_account(actor, token, target_id, data):
    user = super_write(actor, token, target_id)
    username, name, org = account_fields(data)
    if (user.username_normalized, user.organization_id) != (username, org):
        invalidate_session(user.id)
    user.username_normalized, user.display_name, user.organization_id = username, name, org
    audit(actor, user.id, "manager_updated")


def reset_password(actor, token, target_id, data):
    digest = password_hash(data)
    user = super_write(actor, token, target_id)
    user.password_hash = digest
    user.must_change_password = data.get("must_change_password") == "on"
    invalidate_session(user.id)
    audit(actor, user.id, "manager_password_reset")


def account_action(actor, token, target_id, action):
    user = super_write(actor, token, target_id)
    if action == "unlock":
        user.is_active = True
    elif action == "lock":
        user.is_active = False
    if action != "unlock":
        invalidate_session(user.id)
    audit(actor, user.id, f"manager_{action}")


def create_organization(actor, token, data):
    name = data.get("name", "").strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("Tên đơn vị cần từ 1 đến 120 ký tự.")
    super_write(actor, token)
    organization = Organization(name=name)
    db.session.add(organization)
    db.session.flush()
    audit(actor, organization.id, "organization_created", target_type="organization")


def select_organization(actor, token, organization_id):
    super_write(actor, token)
    db.get_or_404(Organization, organization_id)
    db.session.get(LoginSession, actor).organization_id = organization_id
