from datetime import datetime, timezone

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, UniqueConstraint, text
from sqlalchemy.types import TypeDecorator

from .extensions import db


def utc_now():
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    impl = db.DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("UTCDateTime requires an aware datetime")
        value = value.astimezone(timezone.utc)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


class Organization(db.Model):
    __tablename__ = "organizations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)


class User(UserMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'employee')", name="role"),
        CheckConstraint("NOT is_super_admin OR (role = 'admin' AND is_active)", name="owner_active"),
        Index("uq_users_single_owner", "is_super_admin", unique=True,
              sqlite_where=text("is_super_admin"), postgresql_where=text("is_super_admin")),
    )

    id = db.Column(db.Integer, primary_key=True)
    username_normalized = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(16), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)
    login_generation = db.Column(db.Integer, nullable=False, server_default=text("0"))
    created_at_utc = db.Column(UTCDateTime(), nullable=False, default=utc_now)
    organization_id = db.Column(db.ForeignKey("organizations.id"))
    display_name = db.Column(db.String(160))
    is_super_admin = db.Column(db.Boolean, nullable=False, default=False, server_default=text("false"))
    last_login_utc = db.Column(UTCDateTime())


class Employee(db.Model):
    __tablename__ = "employees"
    __table_args__ = (CheckConstraint("end_date IS NULL OR end_date >= start_date", name="employment_dates"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.ForeignKey("users.id"), unique=True)
    employee_code = db.Column(db.String(40), unique=True, nullable=False)
    display_name = db.Column(db.String(160), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date)
    department = db.Column(db.String(120))
    contact = db.Column(db.String(160))
    kiosk_enabled = db.Column(db.Boolean, nullable=False, default=True, server_default=text("1"))


class LoginSession(db.Model):
    __tablename__ = "active_sessions"
    __table_args__ = (CheckConstraint("expires_at_utc > created_at_utc", name="expiry"),)

    user_id = db.Column(db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    token_digest = db.Column(db.String(64), unique=True, nullable=False)
    created_at_utc = db.Column(UTCDateTime(), nullable=False)
    expires_at_utc = db.Column(UTCDateTime(), nullable=False)
    classroom_day = db.Column(db.Date)
    organization_id = db.Column(db.ForeignKey("organizations.id"))


class Student(db.Model):
    __tablename__ = "students"
    __table_args__ = (
        Index("uq_students_live_code", "organization_id", "code", unique=True,
              sqlite_where=text("deleted_at_utc IS NULL"), postgresql_where=text("deleted_at_utc IS NULL")),
        UniqueConstraint("organization_id", "id", name="uq_student_organization_id"),
        {"sqlite_autoincrement": True},
    )

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.ForeignKey("organizations.id"), nullable=False)
    code = db.Column(db.String(40), nullable=False)
    name = db.Column(db.String(160), nullable=False)
    class_name = db.Column(db.String(100), nullable=False)
    registered_on = db.Column(db.Date, nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    face_reference = db.Column(db.LargeBinary)
    face_revision = db.Column(db.Uuid)
    face_model = db.Column(db.String(100))
    face_pipeline = db.Column(db.String(40))
    consent_at = db.Column(UTCDateTime())
    deleted_at_utc = db.Column(UTCDateTime())
    deleted_by_user_id = db.Column(db.ForeignKey("users.id"))


class ClassroomSettings(db.Model):
    __tablename__ = "classroom_settings"

    organization_id = db.Column(db.ForeignKey("organizations.id"), primary_key=True)
    starts = db.Column(db.Time, nullable=False)
    ends = db.Column(db.Time, nullable=False)


class ClassroomDay(db.Model):
    __tablename__ = "classroom_days"

    organization_id = db.Column(db.ForeignKey("organizations.id"), primary_key=True)
    day = db.Column(db.Date, primary_key=True)
    starts = db.Column(db.Time, nullable=False)
    ends = db.Column(db.Time, nullable=False)


class ClassroomMark(db.Model):
    __tablename__ = "classroom_marks"
    __table_args__ = (
        UniqueConstraint("organization_id", "day", "student_id"),
        ForeignKeyConstraint(["organization_id", "day"], ["classroom_days.organization_id", "classroom_days.day"]),
        ForeignKeyConstraint(["organization_id", "student_id"], ["students.organization_id", "students.id"]),
    )

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, nullable=False)
    day = db.Column(db.Date, nullable=False)
    student_id = db.Column(db.Integer)
    code = db.Column(db.String(40))
    name = db.Column(db.String(160))
    class_name = db.Column(db.String(100), nullable=False)
    marked_at = db.Column(UTCDateTime())


class FaceProfile(db.Model):
    __tablename__ = "face_profiles"
    __table_args__ = (CheckConstraint("sample_count > 0", name="sample_count"),)

    employee_id = db.Column(db.ForeignKey("employees.id", ondelete="CASCADE"), primary_key=True)
    revision_id = db.Column(db.Uuid, unique=True, nullable=False)
    embedding_blob = db.Column(db.LargeBinary, nullable=False)
    model_id = db.Column(db.String(100), nullable=False)
    pipeline_version = db.Column(db.String(40), nullable=False)
    sample_count = db.Column(db.Integer, nullable=False)
    enrolled_at_utc = db.Column(UTCDateTime(), nullable=False, default=utc_now)
    enrolled_by_user_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    kiosk_consent_at_utc = db.Column(UTCDateTime())


class KioskDevice(db.Model):
    __tablename__ = "kiosk_devices"

    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(80), nullable=False)
    pairing_digest = db.Column(db.String(64), unique=True)
    pairing_expires_at = db.Column(UTCDateTime(), nullable=False)
    token_digest = db.Column(db.String(64), unique=True)
    expires_at = db.Column(UTCDateTime(), nullable=False)
    revoked_at = db.Column(UTCDateTime())


class LoginAttempt(db.Model):
    __tablename__ = "login_attempts"

    key = db.Column(db.String(64), primary_key=True)
    window_end = db.Column(db.BigInteger, nullable=False, index=True)
    count = db.Column(db.Integer, nullable=False)


class AdminAuditEvent(db.Model):
    __tablename__ = "admin_audit_events"

    id = db.Column(db.Integer, primary_key=True)
    actor_user_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    target_type = db.Column(db.String(32), nullable=False)
    target_id = db.Column(db.Integer, nullable=False)
    action = db.Column(db.String(40), nullable=False)
    created_at_utc = db.Column(UTCDateTime(), nullable=False, default=utc_now, index=True)


class WorkSchedule(db.Model):
    __tablename__ = "work_schedules"
    __table_args__ = (
        CheckConstraint("start_local < end_local", name="daytime_shift"),
        CheckConstraint("weekday_mask BETWEEN 1 AND 127", name="weekday_mask"),
        CheckConstraint(
            "(lunch_start_local IS NULL AND lunch_end_local IS NULL) OR "
            "(lunch_start_local IS NOT NULL AND lunch_end_local IS NOT NULL AND "
            "start_local <= lunch_start_local AND lunch_start_local < lunch_end_local "
            "AND lunch_end_local <= end_local)",
            name="lunch_period",
        ),
        CheckConstraint(
            "late_grace_minutes BETWEEN 0 AND 1439 AND early_grace_minutes BETWEEN 0 AND 1439",
            name="grace_minutes",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    effective_from = db.Column(db.Date, unique=True, nullable=False)
    weekday_mask = db.Column(db.Integer, nullable=False)
    start_local = db.Column(db.Time, nullable=False)
    end_local = db.Column(db.Time, nullable=False)
    lunch_start_local = db.Column(db.Time)
    lunch_end_local = db.Column(db.Time)
    late_grace_minutes = db.Column(db.Integer, nullable=False, default=0)
    early_grace_minutes = db.Column(db.Integer, nullable=False, default=0)
    created_by_user_id = db.Column(db.ForeignKey("users.id"), nullable=False)


class CalendarException(db.Model):
    __tablename__ = "calendar_exceptions"

    work_date = db.Column(db.Date, primary_key=True)
    label = db.Column(db.String(160), nullable=False)
    created_by_user_id = db.Column(db.ForeignKey("users.id"), nullable=False)


class Attendance(db.Model):
    __tablename__ = "attendance_days"
    __table_args__ = (
        UniqueConstraint("employee_id", "work_date", name="uq_attendance_days_employee_date"),
        CheckConstraint("check_out_utc IS NULL OR check_out_utc > check_in_utc", name="time_order"),
    )

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.ForeignKey("employees.id"), nullable=False)
    work_date = db.Column(db.Date, nullable=False, index=True)
    schedule_id = db.Column(db.ForeignKey("work_schedules.id"))
    check_in_utc = db.Column(UTCDateTime(), nullable=False)
    check_out_utc = db.Column(UTCDateTime())


class AttendanceRequest(db.Model):
    __tablename__ = "attendance_requests"
    __table_args__ = (CheckConstraint("action IN ('check-in', 'check-out')", name="action"),)

    employee_id = db.Column(db.ForeignKey("employees.id"), primary_key=True)
    request_key = db.Column(db.Uuid, primary_key=True)
    action = db.Column(db.String(9), nullable=False)
    session_digest = db.Column(db.String(64), nullable=False)
    attendance_day_id = db.Column(db.ForeignKey("attendance_days.id"), nullable=False)
    recorded_at_utc = db.Column(UTCDateTime(), nullable=False)
    similarity = db.Column(db.Float, nullable=False)
