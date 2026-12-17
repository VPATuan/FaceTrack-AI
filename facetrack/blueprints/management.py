from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import LoginSession, Organization, User, utc_now
from ..services import organizations as accounts
from ..services.accounts import employee_search_key
from ..services.attendance import business_timezone
from .auth import require_account

bp = Blueprint("management", __name__, url_prefix="/management")


def require_super(view):
    @require_account("admin")
    @wraps(view)
    def protected(*args, **kwargs):
        if not current_user.is_super_admin:
            abort(403)
        return view(*args, **kwargs)
    return protected


@bp.get("/accounts")
@require_super
def index():
    status = request.args.get("status", "")
    q = request.args.get("q", "").strip()[:160]
    page = max(1, min(request.args.get("page", 1, type=int), 100000))
    query = (select(User, Organization.name, LoginSession.expires_at_utc)
             .outerjoin(Organization, Organization.id == User.organization_id)
             .outerjoin(LoginSession, LoginSession.user_id == User.id).where(User.role == "admin"))
    if status in {"active", "locked"}:
        query = query.where(User.is_active.is_(status == "active"))
    if q:
        term = employee_search_key(q)
        query = query.where(or_(*(func.employee_search_key(func.coalesce(field, "")).contains(term, autoescape=True)
                                  for field in (User.username_normalized, User.display_name, Organization.name))))
    rows = db.session.execute(query.order_by(User.is_super_admin.desc(), User.username_normalized)
                              .offset((page - 1) * 25).limit(26)).all()
    count_rows = dict(db.session.execute(select(User.is_active, func.count())
                      .where(User.role == "admin").group_by(User.is_active)).all())
    organizations = db.session.scalars(select(Organization).order_by(Organization.name)).all()
    active = db.session.get(LoginSession, current_user.id)
    return render_template("management_accounts.html", rows=rows[:25], has_next=len(rows) > 25,
                           page=page, q=q, status=status, active_count=count_rows.get(True, 0),
                           locked_count=count_rows.get(False, 0), organizations=organizations,
                           selected_org=active.organization_id, now=utc_now(), zone=business_timezone())


def mutate(operation, *args, destination="management.index"):
    try:
        operation(current_user.id, session.get("login_token"), *args)
        db.session.commit()
    except (IntegrityError, ValueError) as error:
        db.session.rollback()
        flash(str(error) if isinstance(error, ValueError) else "Tên đăng nhập hoặc đơn vị đã tồn tại.", "danger")
        return redirect(url_for("management.index"), code=303)
    flash("Đã lưu thay đổi.", "success")
    return redirect(url_for(destination), code=303)


@bp.post("/accounts")
@require_super
def create():
    return mutate(accounts.create_account, request.form)


@bp.post("/accounts/<int:user_id>/edit")
@require_super
def edit(user_id):
    return mutate(accounts.update_account, user_id, request.form)


@bp.post("/accounts/<int:user_id>/password")
@require_super
def password(user_id):
    return mutate(accounts.reset_password, user_id, request.form)


@bp.post('/accounts/<int:user_id>/<any("lock","unlock","revoke"):action>')
@require_super
def action(user_id, action):
    return mutate(accounts.account_action, user_id, action)


@bp.post("/organizations")
@require_super
def organization():
    return mutate(accounts.create_organization, request.form)


@bp.post("/organizations/select")
@require_super
def select_organization():
    organization_id = request.form.get("organization_id", type=int)
    if not organization_id or not 0 < organization_id < 2**63:
        abort(400)
    return mutate(accounts.select_organization, organization_id, destination="classroom.overview")
