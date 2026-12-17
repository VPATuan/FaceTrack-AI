from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import ceil
from zoneinfo import ZoneInfo

from flask import current_app
from sqlalchemy import select

from ..extensions import db
from ..models import Attendance, AttendanceRequest, CalendarException, Employee, WorkSchedule, utc_now


@dataclass(frozen=True)
class DefaultScheduleV1:
    id: int | None = None
    weekday_mask: int = 0b0011111
    start_local: time = time(8)
    end_local: time = time(17)
    lunch_start_local: time = time(12)
    lunch_end_local: time = time(13)
    late_grace_minutes: int = 0
    early_grace_minutes: int = 0


DEFAULT_SCHEDULE = DefaultScheduleV1()
PROOF_MAX_AGE_SECONDS = 30

STATUS_LABELS = {
    "present": "Có mặt", "on_time": "Đúng giờ", "late": "Đi muộn",
    "early_leave": "Về sớm", "full_day": "Làm việc đầy đủ",
    "missing_check_out": "Thiếu Check-out", "absent": "Vắng mặt",
    "in_progress": "Đang làm việc", "pending": "Chưa Check-in",
    "day_off": "Ngày nghỉ", "future": "Ngày tương lai", "outside_employment": "Ngoài thời gian làm việc",
}


class AttendanceError(Exception):
    def __init__(self, code, message, status=409):
        super().__init__(message)
        self.code = code
        self.status = status


def business_timezone():
    return current_app.extensions["business_timezone"]


def day_state(employee, day, now, record=None):
    if record is None:
        record = db.session.scalar(select(Attendance).filter_by(employee_id=employee.id, work_date=day))
    if record:
        schedule = db.session.get(WorkSchedule, record.schedule_id) if record.schedule_id is not None else None
    else:
        schedule = db.session.scalar(
            select(WorkSchedule).where(WorkSchedule.effective_from <= day)
            .order_by(WorkSchedule.effective_from.desc()).limit(1)
        )
    schedule = schedule or DEFAULT_SCHEDULE
    holiday = db.session.get(CalendarException, day) if record is None else None
    zone = business_timezone()
    return DayState(employee, day, now.astimezone(zone), zone, record, schedule, holiday)


@dataclass
class DayState:
    employee: Employee
    day: date
    now: datetime
    zone: ZoneInfo
    record: Attendance | None
    schedule: WorkSchedule | DefaultScheduleV1
    holiday: CalendarException | None

    @property
    def employed(self):
        return self.employee.start_date <= self.day and (
            self.employee.end_date is None or self.day <= self.employee.end_date
        )

    @property
    def scheduled(self):
        return self.holiday is None and bool(self.schedule.weekday_mask & (1 << self.day.weekday()))

    def at(self, clock):
        return datetime.combine(self.day, clock, self.zone)

    def blocked(self, action):
        if not self.employed:
            return AttendanceError("OUTSIDE_EMPLOYMENT", "Hôm nay nằm ngoài thời gian làm việc của bạn.")
        if not self.scheduled:
            return AttendanceError("DAY_OFF", "Hôm nay là ngày nghỉ.")
        if action == "check-in":
            if self.record:
                return AttendanceError("ALREADY_CHECKED_IN", "Bạn đã Check-in hôm nay.")
            if self.now >= self.at(self.schedule.end_local):
                return AttendanceError("CHECK_IN_CLOSED", "Đã hết thời gian Check-in hôm nay.")
        else:
            if not self.record:
                return AttendanceError("CHECK_IN_REQUIRED", "Bạn cần Check-in hôm nay trước khi Check-out.")
            if self.record.check_out_utc is not None:
                return AttendanceError("ALREADY_CHECKED_OUT", "Bạn đã Check-out hôm nay.")
            if self.now <= self.record.check_in_utc:
                return AttendanceError("CHECK_OUT_TOO_EARLY", "Check-out phải sau thời điểm Check-in.")
        return None

    def summary(self):
        check_in = self.record.check_in_utc if self.record else None
        check_out = self.record.check_out_utc if self.record else None
        late = early = 0
        worked = None
        flags = []
        if self.day > self.now.date():
            status = "future"
        elif check_in:
            flags.append("present")
            late_limit = self.at(self.schedule.start_local) + timedelta(minutes=self.schedule.late_grace_minutes)
            late = max(0, ceil((check_in - late_limit).total_seconds() / 60))
            flags.append("late" if late else "on_time")
            if check_out:
                early_limit = self.at(self.schedule.end_local) - timedelta(minutes=self.schedule.early_grace_minutes)
                early = max(0, ceil((early_limit - check_out).total_seconds() / 60))
                if early:
                    flags.append("early_leave")
                status = "full_day" if not late and not early else "present"
                if status == "full_day":
                    flags.append(status)
                overlap = 0
                if self.schedule.lunch_start_local is not None:
                    overlap = max(0, (
                        min(check_out, self.at(self.schedule.lunch_end_local))
                        - max(check_in, self.at(self.schedule.lunch_start_local))
                    ).total_seconds())
                worked = int(((check_out - check_in).total_seconds() - overlap) // 60)
            else:
                status = "missing_check_out" if self.day < self.now.date() else "in_progress"
                flags.append(status)
        elif not self.employed:
            status = "outside_employment"
        elif not self.scheduled:
            status = "day_off"
        elif self.now >= self.at(self.schedule.end_local):
            status = "absent"
        else:
            status = "pending"
        flags = flags or [status]
        return {
            "work_date": self.day.isoformat(),
            "check_in_utc": check_in.isoformat() if check_in else None,
            "check_out_utc": check_out.isoformat() if check_out else None,
            "status": status,
            "flags": flags,
            "labels": [STATUS_LABELS[item] for item in flags],
            "late_minutes": late,
            "early_minutes": early,
            "worked_minutes": worked,
            "can_check_in": self.day == self.now.date() and self.blocked("check-in") is None,
            "can_check_out": self.day == self.now.date() and self.blocked("check-out") is None,
        }


def today_state(employee, now=None):
    if now is None:
        now = utc_now()
    return day_state(employee, now.astimezone(business_timezone()).date(), now)



def write_attendance(state, action, stamp, key, digest, similarity):
    employee_id = state.employee.id
    if action == "check-in":
        state.record = Attendance(employee_id=employee_id, work_date=state.day, schedule_id=state.schedule.id,
                                  check_in_utc=stamp)
        db.session.add(state.record)
        db.session.flush()
    else:
        state.record.check_out_utc = stamp

    receipt = AttendanceRequest(employee_id=employee_id, request_key=key, action=action, session_digest=digest,
                                attendance_day_id=state.record.id, recorded_at_utc=stamp, similarity=similarity)
    db.session.add(receipt)
    return receipt
