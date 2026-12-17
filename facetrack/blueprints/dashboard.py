from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from ..models import utc_now
from ..services.analytics import METRICS, dashboard_data, employee_scope, parse_month
from ..services.attendance import business_timezone
from .auth import require_account

bp = Blueprint("dashboard", __name__)


@bp.get("/")
def home():
    return render_template("home.html")


def dashboard_context():
    people, choices, selected = employee_scope(current_user, request.args)
    now = utc_now()
    month = request.args.get("month", now.astimezone(business_timezone()).date().isoformat()[:7])
    try:
        period = parse_month(month)
    except ValueError:
        abort(400, "Tháng không hợp lệ. Dùng YYYY-MM.")
    is_admin = current_user.role == "admin"
    return {
        "data": dashboard_data(people, period, is_admin=is_admin, now=now),
        "month": month, "choices": choices, "selected": selected, "is_admin": is_admin,
        "employee": people[0].employee if people and not is_admin else None,
    }


@bp.get("/dashboard")
@require_account()
def index():
    if current_user.role == "admin" and (
        not current_app.config["LEGACY_EMPLOYEE_MODE"]
        or (current_user.organization_id is not None and not current_user.is_super_admin)
    ):
        return redirect(url_for("classroom.overview"))
    return render_template("dashboard.html", metric_labels=METRICS, **dashboard_context())


@bp.get("/api/dashboard")
@require_account()
def api():
    return jsonify(dashboard_context()["data"])


@bp.get("/health")
def health():
    return jsonify(status="ok")
