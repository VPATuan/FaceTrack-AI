from itertools import islice
from math import ceil

from flask import Blueprint, abort, jsonify, render_template, request, send_file
from flask_login import current_user

from ..models import utc_now
from ..services.analytics import ReportCalendar, calendar_cells, employee_scope, month_period, parse_month, parse_period
from ..services.attendance import business_timezone
from ..services.report_export import attendance_xlsx
from .auth import require_account

bp = Blueprint("history", __name__)
PAGE_SIZE = 25
EXPORT_LIMIT = 25_000


def report_scope():
    people, choices, selected = employee_scope(current_user, request.args)
    now = utc_now()
    today = now.astimezone(business_timezone()).date()
    try:
        period, filters = parse_period(request.args, today)
    except ValueError as error:
        abort(400, str(error))
    if selected is not None:
        filters["employee_id"] = selected
    return ReportCalendar(people, period, now), filters, choices, selected


def table_page(report):
    page = request.args.get("page", "1")
    if not page.isascii() or not page.isdigit() or not 1 <= len(page) <= 7 or int(page) < 1:
        abort(400, "Số trang không hợp lệ.")
    page = int(page)
    pages = max(1, ceil(report.row_count() / PAGE_SIZE))
    if page > pages:
        abort(404)
    offset = (page - 1) * PAGE_SIZE
    return page, pages, list(islice(report.rows(), offset, offset + PAGE_SIZE))


def calendar_month(report, filters):
    first = month_period(report.period.start)
    last = month_period(report.period.end)
    try:
        month = parse_month(request.args.get("calendar", first.start.isoformat()[:7]))
    except ValueError:
        abort(400, "Tháng trên lịch không hợp lệ.")
    if not first.start <= month.start <= last.start:
        abort(400, "Tháng trên lịch phải nằm trong khoảng lọc.")
    nav = {
        "previous": month.start.replace(day=1).toordinal() - 1 if month.start > first.start else None,
        "next": month.end.toordinal() + 1 if month.start < last.start else None,
    }
    params = {
        name: dict(filters, calendar=month.start.fromordinal(ordinal).isoformat()[:7])
        for name, ordinal in nav.items() if ordinal is not None
    }
    return month, params


@bp.get("/history")
@require_account()
def index():
    report, filters, choices, selected = report_scope()
    page, pages, rows = table_page(report)
    month, nav = calendar_month(report, filters)
    is_admin = current_user.role == "admin"
    return render_template(
        "history.html", records=rows, filters=filters, choices=choices, selected=selected,
        page=page, pages=pages, nav=nav, is_admin=is_admin, calendar_month=month.start.isoformat()[:7],
        cells=calendar_cells(report, month, single=(not is_admin or selected is not None)),
        period=report.period,
    )


@bp.get("/api/history")
@require_account()
def api():
    report, _, _, _ = report_scope()
    page, pages, rows = table_page(report)
    return jsonify(page=page, pages=pages, total=report.row_count(), rows=rows)


@bp.get("/api/history/calendar")
@require_account()
def calendar_api():
    report, filters, _, selected = report_scope()
    month, _ = calendar_month(report, filters)
    return jsonify(month=month.start.isoformat()[:7],
                   cells=calendar_cells(report, month, single=(current_user.role == "employee" or selected is not None)))


@bp.get("/api/history/export.xlsx")
@require_account()
def export():
    report, _, _, _ = report_scope()
    if report.row_count() > EXPORT_LIMIT:
        abort(400, "Báo cáo vượt quá 25.000 dòng. Hãy thu hẹp khoảng ngày hoặc chọn nhân viên.")
    output = attendance_xlsx(report.rows())
    return send_file(output, as_attachment=True,
                     download_name=f"cham-cong-{report.period.start}-{report.period.end}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
