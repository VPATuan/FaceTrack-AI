from bisect import bisect_right
from calendar import monthrange
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import re

from flask import abort
from sqlalchemy import func, select

from ..extensions import db
from ..models import Attendance, CalendarException, Employee, User, WorkSchedule, utc_now
from .attendance import DEFAULT_SCHEDULE, DayState, business_timezone


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    def days(self, reverse=False):
        offsets = range((self.end - self.start).days + 1)
        for offset in reversed(offsets) if reverse else offsets:
            yield self.start + timedelta(days=offset)


def month_period(day):
    return Period(day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1]))


def parse_month(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise ValueError("Tháng phải có định dạng YYYY-MM.")
    return month_period(date.fromisoformat(f"{value}-01"))


def parse_period(args, today):
    requested = [key for key, field in (("month", "month"), ("year", "year"), ("range", "from"))
                 if field in args or (key == "range" and "to" in args)]
    if len(requested) > 1:
        raise ValueError("Chỉ chọn một bộ lọc kỳ.")
    if not requested:
        return month_period(today), {"month": today.isoformat()[:7]}
    mode = requested[0]
    if mode == "month":
        return parse_month(args["month"]), {"month": args["month"]}
    if mode == "year":
        year = args["year"]
        if not re.fullmatch(r"[0-9]{4}", year):
            raise ValueError("Năm phải có định dạng YYYY.")
        return Period(date(int(year), 1, 1), date(int(year), 12, 31)), {"year": year}

    bounds = [args.get(key, "") for key in ("from", "to")]
    if not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) for value in bounds):
        raise ValueError("Hãy nhập đủ hai ngày theo định dạng YYYY-MM-DD.")
    start, end = map(date.fromisoformat, bounds)
    if start > end or (end - start).days >= 366:
        raise ValueError("Khoảng ngày phải hợp lệ và tối đa 366 ngày.")
    return Period(start, end), {"from": start.isoformat(), "to": end.isoformat()}


@dataclass(frozen=True)
class Person:
    employee: Employee
    active: bool

    def employed_on(self, day):
        return self.employee.start_date <= day and (self.employee.end_date is None or day <= self.employee.end_date)


def employee_scope(user, args):
    query = select(Employee, func.coalesce(User.is_active, Employee.kiosk_enabled)).outerjoin(
        User, Employee.user_id == User.id
    ).where((User.role == "employee") | Employee.user_id.is_(None))
    if user.role == "employee":
        if "employee_id" in args:
            abort(403)
        people = [Person(*row) for row in db.session.execute(query.where(Employee.user_id == user.id))]
        return people, [], None

    people = [Person(*row) for row in db.session.execute(query.order_by(Employee.display_name, Employee.id))]
    raw = args.get("employee_id")
    if not raw:
        return people, people, None
    if not re.fullmatch(r"[1-9][0-9]{0,18}", raw):
        abort(400, "Mã nhân viên không hợp lệ.")
    selected = [person for person in people if person.employee.id == int(raw)]
    if not selected:
        abort(404, "Không tìm thấy nhân viên.")
    return selected, people, int(raw)


class ReportCalendar:
    def __init__(self, people, period, now):
        self.people = people
        self.period = period
        self.zone = business_timezone()
        self.now = now.astimezone(self.zone)
        ids = [person.employee.id for person in people]
        schedules = db.session.scalars(
            select(WorkSchedule).where(WorkSchedule.effective_from <= period.end).order_by(WorkSchedule.effective_from)
        ).all()
        self.schedules = {schedule.id: schedule for schedule in schedules}
        self.schedule_dates = [schedule.effective_from for schedule in schedules]
        self.schedule_versions = schedules
        self.holidays = {
            item.work_date: item for item in db.session.scalars(
                select(CalendarException).where(CalendarException.work_date.between(period.start, period.end))
            )
        }
        self.records = {
            (item.employee_id, item.work_date): item for item in db.session.scalars(
                select(Attendance).where(Attendance.employee_id.in_(ids), Attendance.work_date.between(period.start, period.end))
            )
        } if ids else {}

    def state(self, person, day):
        record = self.records.get((person.employee.id, day))
        if record:
            schedule = self.schedules.get(record.schedule_id)
            if schedule is None and record.schedule_id is not None:
                schedule = db.session.get(WorkSchedule, record.schedule_id)
        else:
            index = bisect_right(self.schedule_dates, day) - 1
            schedule = self.schedule_versions[index] if index >= 0 else None
        return DayState(person.employee, day, self.now, self.zone, record,
                        schedule or DEFAULT_SCHEDULE, self.holidays.get(day) if record is None else None)

    def rows(self):
        for day in self.period.days(reverse=True):
            for person in self.people:
                if person.employed_on(day):
                    yield self.row(person, day)

    def row(self, person, day):
        state = self.state(person, day)
        employee = person.employee
        body = state.summary()
        record = state.record
        check_in = record.check_in_utc.astimezone(self.zone) if record else None
        check_out = record.check_out_utc.astimezone(self.zone) if record and record.check_out_utc else None
        return dict(body, employee_code=employee.employee_code, employee_name=employee.display_name,
                    check_in_local=check_in.isoformat() if check_in else None,
                    check_out_local=check_out.isoformat() if check_out else None,
                    tone=status_tone(body))

    def row_count(self):
        return sum(max(0, (
            min(self.period.end, person.employee.end_date or self.period.end)
            - max(self.period.start, person.employee.start_date)
        ).days + 1) for person in self.people)

    def recent(self, limit=8):
        people = {person.employee.id: person for person in self.people}
        events = [
            (stamp, person, record.work_date, label)
            for record in self.records.values() for person in (people[record.employee_id],)
            if person.employed_on(record.work_date)
            for stamp, label in ((record.check_in_utc, "Check-in"), (record.check_out_utc, "Check-out"))
            if stamp and stamp <= self.now
        ]
        events.sort(key=lambda event: event[0], reverse=True)
        return [
            dict(self.row(person, day), event=label, event_at=stamp.astimezone(self.zone).isoformat())
            for stamp, person, day, label in events[:limit]
        ]


def status_tone(summary):
    flags = summary["flags"]
    for keys, tone in (
        (("absent",), "absent"), (("missing_check_out",), "missing"),
        (("late", "early_leave"), "exception"), (("full_day",), "full"),
        (("present", "pending"), "open"),
    ):
        if any(key in flags for key in keys):
            return tone
    return "muted"


METRICS = {
    "scheduled": "Ngày làm việc theo lịch", "check_in": "Ngày đã Check-in", "full_day": "Ngày làm việc đầy đủ",
    "on_time": "Ngày đúng giờ", "late": "Ngày đi muộn", "early_leave": "Ngày về sớm",
    "absent": "Ngày vắng mặt", "missing_check_out": "Ngày thiếu Check-out",
    "worked_minutes": "Giờ làm việc thực tế", "late_minutes": "Tổng phút đi muộn",
}


def daily_counts(report, day):
    counts = Counter()
    for person in report.people:
        state = report.state(person, day)
        if not state.employed:
            continue
        summary = state.summary()
        present = summary["status"] != "future" and summary["check_in_utc"] is not None
        counts["scheduled"] += state.scheduled
        counts["check_in"] += present
        counts.update(flag for flag in summary["flags"] if flag in METRICS)
        counts["worked_minutes"] += summary["worked_minutes"] or 0
        counts["late_minutes"] += summary["late_minutes"]
        if state.scheduled and state.now >= state.at(state.schedule.end_local):
            counts["closed_days"] += 1
            counts["attended_closed_days"] += present
    return counts


def dashboard_data(people, period, *, is_admin, now=None):
    if now is None:
        now = utc_now()
    today = now.astimezone(business_timezone()).date()
    year = Period(date(period.start.year, 1, 1), date(period.start.year, 12, 31))
    report = ReportCalendar(people, year, now)
    month_totals, weeks, months = Counter(), {}, {}
    for day in year.days():
        counts = daily_counts(report, day)
        months.setdefault(day.isoformat()[:7], Counter()).update(counts)
        if period.start <= day <= period.end:
            monday = max(period.start, day - timedelta(days=day.weekday()))
            weeks.setdefault(monday.isoformat(), Counter()).update(counts)
            month_totals.update(counts)

    current_report = report if year.start <= today <= year.end else ReportCalendar(people, Period(today, today), now)
    active = [person for person in people if person.active and person.employed_on(today)]
    current = [current_report.state(person, today).summary() for person in active]
    today_admin = {
        "active": len(active),
        "check_in": sum("present" in summary["flags"] for summary in current),
        "on_time": sum("on_time" in summary["flags"] for summary in current),
        "late": sum("late" in summary["flags"] for summary in current),
        "pending": sum(summary["status"] == "pending" for summary in current),
        "absent": sum(summary["status"] == "absent" for summary in current),
    }
    closed = month_totals["closed_days"]
    return {
        "today_date": today.isoformat(),
        "today": current_report.state(people[0], today).summary() if people and not is_admin else None,
        "admin_today": today_admin,
        "metrics": {key: month_totals[key] for key in METRICS},
        "attendance_rate": round(100 * month_totals["attended_closed_days"] / closed, 1) if closed else None,
        "closed_days": closed,
        "attended_closed_days": month_totals["attended_closed_days"],
        "weekly": chart_series(weeks),
        "monthly": chart_series(months),
        "recent": ReportCalendar(people, period, now).recent(),
    }


def chart_series(buckets):
    keys = ("check_in", "late", "early_leave", "absent", "missing_check_out")
    return {"labels": list(buckets), "series": {key: [item[key] for item in buckets.values()] for key in keys}}


def calendar_cells(report, month, *, single):
    cells = [None] * month.start.weekday()
    for day in month.days():
        if not report.period.start <= day <= report.period.end:
            cells.append({"date": day.isoformat(), "day": day.day, "tone": "muted", "labels": ["Ngoài kỳ lọc"]})
            continue
        summaries = [report.state(person, day).summary() for person in report.people
                     if single or person.employed_on(day)]
        if single and summaries:
            item = summaries[0]
            labels, tone = item["labels"], status_tone(item)
        else:
            statuses = Counter()
            tones = set()
            for summary in summaries:
                flags = summary["flags"]
                if "present" in flags:
                    statuses["Có mặt"] += 1
                if "late" in flags:
                    statuses["Đi muộn"] += 1
                if "early_leave" in flags:
                    statuses["Về sớm"] += 1
                if "full_day" in flags:
                    statuses["Làm việc đầy đủ"] += 1
                if summary["status"] not in {"present", "full_day", "in_progress"}:
                    statuses[summary["labels"][-1]] += 1
                tones.add(status_tone(summary))
            labels = [f"{value} {key.lower()}" for key, value in statuses.items()] or ["Không có nhân viên"]
            tone = next((value for value in ("absent", "missing", "exception", "full", "open") if value in tones), "muted")
        cells.append({"date": day.isoformat(), "day": day.day, "tone": tone, "labels": labels})
    return cells
