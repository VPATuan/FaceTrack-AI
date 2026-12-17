import re
from datetime import date, time, timedelta

from sqlalchemy import select

from ..extensions import db
from ..models import CalendarException, WorkSchedule, utc_now
from .accounts import audit, require_locked_admin
from .attendance import DEFAULT_SCHEDULE, business_timezone


WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")


def local_today():
    return utc_now().astimezone(business_timezone()).date()


def future_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Ngày phải có định dạng YYYY-MM-DD.")
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Ngày trên lịch không hợp lệ.") from None
    if day <= local_today():
        raise ValueError("Chỉ được thay đổi lịch từ ngày mai theo giờ Việt Nam.")
    return day


def parse_clock(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
        raise ValueError("Giờ phải có định dạng HH:MM.")
    try:
        return time.fromisoformat(value)
    except ValueError:
        raise ValueError("Giờ phải nằm trong khoảng 00:00–23:59.") from None


def schedule_fields(data):
    days = data.get("weekdays")
    if not isinstance(days, list) or not days or any(type(day) is not int or not 0 <= day < 7 for day in days):
        raise ValueError("Hãy chọn ít nhất một ngày làm việc hợp lệ.")
    start = parse_clock(data.get("start_local"))
    end = parse_clock(data.get("end_local"))
    if start >= end:
        raise ValueError("Giờ kết thúc phải sau giờ bắt đầu trong cùng ngày.")

    lunch_start = data.get("lunch_start_local")
    lunch_end = data.get("lunch_end_local")
    if lunch_start in (None, "") and lunch_end in (None, ""):
        lunch_start = lunch_end = None
    else:
        lunch_start, lunch_end = parse_clock(lunch_start), parse_clock(lunch_end)
        if not start <= lunch_start < lunch_end <= end:
            raise ValueError("Nghỉ trưa phải nằm trong ca và kết thúc sau giờ bắt đầu nghỉ.")

    return {
        "weekday_mask": sum(1 << day for day in set(days)),
        "start_local": start, "end_local": end,
        "lunch_start_local": lunch_start, "lunch_end_local": lunch_end,
    }


def create_schedule(actor_id, token, data):
    fields = schedule_fields(data)
    require_locked_admin(actor_id, token)
    effective = future_date(data.get("effective_from"))
    schedule = WorkSchedule(effective_from=effective, created_by_user_id=actor_id, **fields)
    db.session.add(schedule)
    db.session.flush()
    audit(actor_id, schedule.id, "work_schedule_created", target_type="work_schedule")
    db.session.commit()
    return schedule.id


def create_holiday(actor_id, token, data):
    label = data.get("label")
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 160:
        raise ValueError("Tên ngày nghỉ cần từ 1 đến 160 ký tự.")
    require_locked_admin(actor_id, token)
    day = future_date(data.get("work_date"))
    db.session.add(CalendarException(work_date=day, label=label.strip(), created_by_user_id=actor_id))
    audit(actor_id, day.toordinal(), "calendar_exception_created", target_type="calendar_exception")
    db.session.commit()
    return day.isoformat()


def delete_holiday(actor_id, token, value):
    require_locked_admin(actor_id, token)
    day = future_date(value)
    holiday = db.get_or_404(CalendarException, day)
    db.session.delete(holiday)
    audit(actor_id, day.toordinal(), "calendar_exception_deleted", target_type="calendar_exception")
    db.session.commit()


def schedule_view(schedule):
    return {
        "id": schedule.id,
        "effective_from": schedule.effective_from.isoformat() if schedule.id is not None else None,
        "start_local": schedule.start_local.isoformat(timespec="minutes"),
        "end_local": schedule.end_local.isoformat(timespec="minutes"),
        "lunch_start_local": schedule.lunch_start_local.isoformat(timespec="minutes") if schedule.lunch_start_local else "",
        "lunch_end_local": schedule.lunch_end_local.isoformat(timespec="minutes") if schedule.lunch_end_local else "",
        "weekdays": [index for index in range(len(WEEKDAYS)) if schedule.weekday_mask & (1 << index)],
    }


def schedules():
    return db.session.scalars(select(WorkSchedule).order_by(WorkSchedule.effective_from.desc())).all()


def holidays():
    return db.session.scalars(select(CalendarException).order_by(CalendarException.work_date.desc())).all()


def schedule_context():
    today = local_today()
    versions = schedules()
    current = next((schedule for schedule in versions if schedule.effective_from <= today), DEFAULT_SCHEDULE)
    return {
        "current": schedule_view(current), "versions": [schedule_view(schedule) for schedule in versions],
        "holidays": holidays(), "today": today, "first_date": (today + timedelta(days=1)).isoformat(),
        "weekday_labels": WEEKDAYS,
    }
