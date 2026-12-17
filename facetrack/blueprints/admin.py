from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, session, url_for
from datetime import date

from flask_login import current_user
from sqlalchemy import false, func, or_, select
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import AdminAuditEvent, Employee, FaceProfile, User
from ..services import work_schedules as work
from ..services.accounts import create_employee, employee_accounts, employee_search_key, reset_employee_password, update_employee
from ..services.attendance import business_timezone
from .auth import require_account

bp = Blueprint("admin", __name__)
PAGE_SIZE = 20
AUDIT_LABELS = {
    "employee_created": "Tạo tài khoản nhân viên",
    "employee_updated": "Cập nhật hồ sơ nhân viên",
    "username_changed": "Đổi tên đăng nhập",
    "employee_locked": "Khóa tài khoản",
    "employee_unlocked": "Mở khóa tài khoản",
    "password_reset": "Đặt lại mật khẩu",
    "face_profile_saved": "Lưu mẫu khuôn mặt",
    "face_profile_revoked": "Thu hồi mẫu khuôn mặt",
    "work_schedule_created": "Tạo phiên bản lịch làm việc",
    "calendar_exception_created": "Thêm ngày nghỉ",
    "calendar_exception_deleted": "Bỏ ngày nghỉ",
    "kiosk_device_issued": "Cấp quyền thiết bị Kiosk",
    "kiosk_device_revoked": "Thu hồi quyền thiết bị Kiosk",
    "kiosk_employee_created": "Tạo hồ sơ nhân viên Kiosk",
    "kiosk_employee_enabled": "Mở chấm công tại Kiosk",
    "kiosk_employee_disabled": "Khóa chấm công tại Kiosk",
    "manager_created": "Tạo tài khoản quản lý",
    "manager_updated": "Chỉnh sửa tài khoản quản lý",
    "manager_password_reset": "Đặt lại mật khẩu quản lý",
    "manager_lock": "Khóa tài khoản quản lý",
    "manager_unlock": "Mở khóa tài khoản quản lý",
    "manager_revoke": "Thu hồi phiên quản lý",
    "organization_created": "Tạo đơn vị",
    "student_soft_deleted": "Chuyển sinh viên vào Thùng rác",
    "student_restored": "Khôi phục sinh viên",
    "student_purged": "Xóa vĩnh viễn sinh viên",
}


def page_number():
    page = request.args.get("page", default=1, type=int)
    if not 1 <= page <= 1_000_000:
        abort(400, "Số trang không hợp lệ.")
    return page


@bp.get("/administration")
@require_account("admin")
def index():
    return render_template("administration.html", page=employee_page())


def employee_page():
    page = page_number()
    query_text = request.args.get("q", "").strip()
    if len(query_text) > 160:
        abort(400, "Từ khóa tìm kiếm quá dài.")
    query = employee_accounts().outerjoin(FaceProfile, FaceProfile.employee_id == Employee.id).add_columns(
        FaceProfile.employee_id.is_not(None).label("face_registered")
    )
    if query_text:
        sqlite = db.engine.dialect.name == "sqlite"
        normalizer = func.employee_search_key if sqlite else func.lower
        term = employee_search_key(query_text) if sqlite else query_text.lower()
        query = query.where(or_(*(normalizer(field).contains(term, autoescape=True) for field in (
            Employee.display_name, Employee.employee_code, User.username_normalized,
        ))) if term else false())
    rows = db.session.execute(query.order_by(Employee.display_name, User.id)
                              .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1)).all()
    return {"rows": rows[:PAGE_SIZE], "number": page, "has_next": len(rows) > PAGE_SIZE, "q": query_text}


@bp.get("/api/admin/users")
@require_account("admin")
def list_users():
    page = employee_page()
    return jsonify(page=page["number"], has_next=page["has_next"], items=[
        {
            "id": user.id, "employee_id": employee.id, "username": user.username_normalized, "is_active": user.is_active,
            "employee_code": employee.employee_code, "display_name": employee.display_name,
            "start_date": employee.start_date.isoformat(), "face_registered": registered,
        }
        for user, employee, registered in page["rows"]
    ])


def form_or_json():
    data = request.get_json() if request.is_json else request.form.to_dict()
    if not isinstance(data, dict):
        abort(400)
    return data


def mutate(operation, *args, created=False, destination="admin.index",
           conflict_message="Tên đăng nhập hoặc mã nhân viên đã tồn tại.",
           success_message="Đã cập nhật tài khoản nhân viên."):
    json_response = request.is_json or request.method == "DELETE"
    try:
        result = operation(current_user.id, session.get("login_token"), *args)
    except (ValueError, IntegrityError) as error:
        db.session.rollback()
        conflict = isinstance(error, IntegrityError)
        message = conflict_message if conflict else str(error)
        if json_response:
            return jsonify(error={"code": "CONFLICT" if conflict else "INVALID_INPUT", "message": message}), 409 if conflict else 400
        flash(message, "danger")
    else:
        if json_response:
            return (jsonify(id=result), 201) if created else (jsonify(ok=True), 200)
        flash(success_message, "success")
    filters = {"q": request.form.get("q", "")[:160]} if destination == "admin.index" and request.form.get("q") else {}
    return redirect(url_for(destination, **filters), code=303)


@bp.post("/api/admin/users")
@require_account("admin")
def create_user():
    return mutate(create_employee, form_or_json(), created=True)


@bp.patch("/api/admin/users/<int:user_id>")
@require_account("admin")
def patch_user(user_id):
    if not request.is_json:
        abort(415)
    return mutate(update_employee, user_id, form_or_json())


@bp.post("/administration/users/<int:user_id>")
@require_account("admin")
def update_user_form(user_id):
    fields = {
        "display_name": request.form.get("display_name", ""),
        "employee_code": request.form.get("employee_code", ""),
        "start_date": request.form.get("start_date", ""),
        "is_active": request.form.get("is_active") == "on",
    }
    for key in ("username", "department", "contact"):
        if key in request.form:
            fields[key] = request.form[key]
    return mutate(update_employee, user_id, fields)


@bp.post("/api/admin/users/<int:user_id>/reset-password")
@require_account("admin")
def reset_password(user_id):
    return mutate(reset_employee_password, user_id, form_or_json().get("password"),
                  success_message="Đã đặt lại mật khẩu và thu hồi phiên đăng nhập của nhân viên.")


@bp.get("/administration/work-schedules")
@require_account("admin")
def work_schedule_page():
    return render_template("admin_schedules.html", **work.schedule_context())


@bp.get("/api/admin/work-schedules")
@require_account("admin")
def list_work_schedules():
    context = work.schedule_context()
    return jsonify(current=context["current"], items=context["versions"])


@bp.post("/api/admin/work-schedules")
@require_account("admin")
def add_work_schedule():
    fields = form_or_json()
    if not request.is_json:
        fields["weekdays"] = [int(day) if len(day) == 1 and day in "0123456" else None
                              for day in request.form.getlist("weekdays")]
    return mutate(work.create_schedule, fields, created=True, destination="admin.work_schedule_page",
                  conflict_message="Đã có phiên bản lịch cho ngày hiệu lực này.",
                  success_message="Đã lưu phiên bản lịch làm việc.")


@bp.get("/api/admin/calendar-exceptions")
@require_account("admin")
def list_calendar_exceptions():
    return jsonify(items=[{"work_date": row.work_date.isoformat(), "label": row.label} for row in work.holidays()])


@bp.post("/api/admin/calendar-exceptions")
@require_account("admin")
def add_calendar_exception():
    return mutate(work.create_holiday, form_or_json(), created=True, destination="admin.work_schedule_page",
                  conflict_message="Ngày này đã là ngày nghỉ.", success_message="Đã thêm ngày nghỉ.")


@bp.delete("/api/admin/calendar-exceptions/<date_value>")
@bp.post("/administration/calendar-exceptions/<date_value>/remove")
@require_account("admin")
def remove_calendar_exception(date_value):
    return mutate(work.delete_holiday, date_value, destination="admin.work_schedule_page",
                  success_message="Đã bỏ ngày nghỉ.")


def audit_page():
    page = page_number()
    query = select(AdminAuditEvent, User.username_normalized).join(User, AdminAuditEvent.actor_user_id == User.id)
    rows = db.session.execute(query.order_by(AdminAuditEvent.created_at_utc.desc(), AdminAuditEvent.id.desc())
                              .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1)).all()
    return {
        "number": page, "has_next": len(rows) > PAGE_SIZE,
        "items": [
            {
                "action": event.action, "label": AUDIT_LABELS.get(event.action, event.action),
                "actor": username, "target_type": event.target_type, "target_id": event.target_id,
                "target": audit_target(event),
                "created_at": event.created_at_utc.astimezone(business_timezone()).isoformat(),
            }
            for event, username in rows[:PAGE_SIZE]
        ],
    }


def audit_target(event):
    if event.target_type == "calendar_exception":
        return f"Ngày nghỉ {date.fromordinal(event.target_id).isoformat()}"
    label = {"user": "Tài khoản", "work_schedule": "Lịch làm việc",
             "employee": "Nhân viên", "kiosk": "Thiết bị Kiosk",
             "organization": "Đơn vị", "student": "Sinh viên"}.get(event.target_type, "Đối tượng")
    return f"{label} #{event.target_id}"


@bp.get("/administration/audit")
@require_account("admin")
def audit_log():
    return render_template("admin_audit.html", page=audit_page())


@bp.get("/api/admin/audit")
@require_account("admin")
def audit_api():
    return jsonify(audit_page())

