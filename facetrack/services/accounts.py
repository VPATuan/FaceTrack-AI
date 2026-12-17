from datetime import date
from unicodedata import category, normalize

from flask import abort
from sqlalchemy import func, select
from werkzeug.security import generate_password_hash

from ..extensions import db
from ..models import AdminAuditEvent, Attendance, Employee, LoginSession, User
from .auth import lock_users, normalize_username, session_matches, valid_password, valid_username


def employee_accounts():
    return select(User, Employee).join(Employee, Employee.user_id == User.id).where(User.role == "employee")


def employee_search_key(value):
    decomposed = normalize("NFD", value.casefold().replace("đ", "d"))
    return "".join(char for char in decomposed if category(char) != "Mn")


def require_locked_admin(actor_id, token, target_id=None):
    users = lock_users(actor_id) if target_id is None else lock_users(actor_id, target_id)
    actor = users.get(actor_id)
    active = db.session.get(LoginSession, actor_id)
    if not actor or not actor.is_active or not session_matches(active, token):
        abort(401)
    if actor.role != "admin" or actor.must_change_password or active.classroom_day is not None:
        abort(403)
    return users.get(target_id)


def audit(actor_id, target_id, action, *, target_type="user"):
    db.session.add(AdminAuditEvent(actor_user_id=actor_id, target_type=target_type, target_id=target_id, action=action))


def employee_fields(data):
    name = data.get("display_name", "")
    code = data.get("employee_code", "")
    start = data.get("start_date", "")
    if not all(isinstance(value, str) for value in (name, code, start)):
        raise ValueError("Thông tin nhân viên không hợp lệ.")
    name, code = name.strip(), code.strip()
    if not 1 <= len(name) <= 160 or not 1 <= len(code) <= 40:
        raise ValueError("Hãy nhập họ tên và mã nhân viên hợp lệ.")
    try:
        start_date = date.fromisoformat(start)
    except ValueError:
        raise ValueError("Ngày bắt đầu làm việc không hợp lệ.") from None
    fields = {"display_name": name, "employee_code": code, "start_date": start_date}
    for key, limit in (("department", 120), ("contact", 160)):
        if key in data:
            value = data[key]
            if not isinstance(value, str) or len(value.strip()) > limit:
                raise ValueError("Phòng ban hoặc thông tin liên hệ không hợp lệ.")
            fields[key] = value.strip() or None
    return fields


def create_employee(actor_id, token, data):
    fields = employee_fields(data)
    username = data.get("username", "")
    password = data.get("password", "")
    if not isinstance(username, str) or not valid_username(normalize_username(username)):
        raise ValueError("Tên đăng nhập cần 3–80 ký tự, chỉ gồm chữ, số, dấu chấm, gạch dưới hoặc gạch ngang.")
    if not isinstance(password, str) or not valid_password(password):
        raise ValueError("Mật khẩu tạm cần từ 12 đến 128 ký tự.")
    password_hash = generate_password_hash(password)
    require_locked_admin(actor_id, token)
    user = User(username_normalized=normalize_username(username), password_hash=password_hash,
                role="employee", must_change_password=True)
    db.session.add(user)
    db.session.flush()
    db.session.add(Employee(user_id=user.id, **fields))
    audit(actor_id, user.id, "employee_created")
    db.session.commit()
    return user.id


def update_employee(actor_id, token, target_id, data):
    user = require_locked_admin(actor_id, token, target_id)
    employee = target_employee(user)
    profile_fields = {"display_name", "employee_code", "start_date", "department", "contact"}
    if not data or set(data) - (profile_fields | {"is_active", "username"}):
        raise ValueError("Trường cập nhật không hợp lệ.")
    if profile_fields.intersection(data):
        current = {
            "display_name": employee.display_name, "employee_code": employee.employee_code,
            "start_date": employee.start_date.isoformat(),
            "department": employee.department or "", "contact": employee.contact or "",
        }
        fields = employee_fields(current | {key: data[key] for key in profile_fields if key in data})
        if employee.end_date and fields["start_date"] > employee.end_date:
            raise ValueError("Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.")
        if employee.start_date != fields["start_date"]:
            first_record = db.session.scalar(select(func.min(Attendance.work_date)).where(Attendance.employee_id == employee.id))
            if first_record and fields["start_date"] > first_record:
                raise ValueError("Ngày bắt đầu không thể nằm sau bản ghi chấm công đầu tiên.")
        changes = {key: value for key, value in fields.items() if getattr(employee, key) != value}
        if changes:
            for key, value in changes.items():
                setattr(employee, key, value)
            audit(actor_id, target_id, "employee_updated")
    if "username" in data:
        username = data["username"]
        if not isinstance(username, str) or not valid_username(normalize_username(username)):
            raise ValueError("Tên đăng nhập không hợp lệ.")
        username = normalize_username(username)
        if user.username_normalized != username:
            user.username_normalized = username
            invalidate_session(target_id)
            audit(actor_id, target_id, "username_changed")
    if "is_active" in data:
        if not isinstance(data["is_active"], bool):
            raise ValueError("Trạng thái tài khoản không hợp lệ.")
        if user.is_active != data["is_active"]:
            user.is_active = data["is_active"]
            invalidate_session(target_id)
            audit(actor_id, target_id, "employee_unlocked" if user.is_active else "employee_locked")
    db.session.commit()


def reset_employee_password(actor_id, token, target_id, password):
    if not isinstance(password, str) or not valid_password(password):
        raise ValueError("Mật khẩu tạm cần từ 12 đến 128 ký tự.")
    password_hash = generate_password_hash(password)
    user = require_locked_admin(actor_id, token, target_id)
    target_employee(user)
    user.password_hash = password_hash
    user.must_change_password = True
    invalidate_session(target_id)
    audit(actor_id, target_id, "password_reset")
    db.session.commit()


def target_employee(user):
    if not user or user.role != "employee":
        abort(404)
    employee = db.session.scalar(select(Employee).where(Employee.user_id == user.id))
    if employee is None:
        abort(404)
    return employee


def invalidate_session(user_id):
    active = db.session.get(LoginSession, user_id)
    if active:
        db.session.delete(active)
