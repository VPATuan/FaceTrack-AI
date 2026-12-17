from collections import Counter
from datetime import datetime, time, timezone

from sqlalchemy import select, update

from ..ai.recognition import MODEL_ID, PIPELINE_VERSION
from ..extensions import db
from ..models import ClassroomDay, ClassroomMark, ClassroomSettings, Student
from .attendance import business_timezone


def local_now():
    return datetime.now(business_timezone())


def schedule(organization_id):
    settings = db.session.get(ClassroomSettings, organization_id)
    return (settings.starts, settings.ends) if settings else (time(7, 30), time(17))


def gallery(organization_id, day, *, references=False, class_name=None):
    columns = [Student.id, Student.face_revision]
    if references:
        columns.append(Student.face_reference)
    query = (
        select(*columns).join(ClassroomMark)
        .where(Student.organization_id == organization_id, ClassroomMark.day == day, Student.active.is_(True),
               Student.deleted_at_utc.is_(None),
               Student.consent_at.is_not(None), Student.face_model == MODEL_ID,
               Student.face_pipeline == PIPELINE_VERSION, Student.face_revision.is_not(None),
               Student.face_reference.is_not(None))
        .order_by(Student.id)
    )
    if class_name is not None:
        query = query.where(ClassroomMark.class_name == class_name, Student.class_name == class_name)
    return db.session.execute(query).all()


def end_at(day):
    return datetime.combine(day.day, day.ends, business_timezone())


def student_mark(organization_id, day, student_id):
    return db.session.scalar(select(ClassroomMark).filter_by(
        organization_id=organization_id, day=day, student_id=student_id,
    ))


def mark_once(record, now):
    """Keep the first timestamp even if another writer already marked the row."""
    changed = db.session.execute(
        update(ClassroomMark).where(ClassroomMark.id == record.id, ClassroomMark.marked_at.is_(None))
        .values(marked_at=now.astimezone(timezone.utc)).execution_options(synchronize_session=False)
    ).rowcount == 1
    db.session.refresh(record)
    return changed


def add_to_open_roster(student, now):
    day = db.session.get(ClassroomDay, (student.organization_id, now.date()))
    if (student.active and day and now < end_at(day)
            and student_mark(student.organization_id, day.day, student.id) is None):
        db.session.add(ClassroomMark(organization_id=student.organization_id, day=day.day, student_id=student.id,
                                     code=student.code, name=student.name, class_name=student.class_name))


def mark_status(mark, day, now):
    if mark.marked_at is None:
        return "Vắng mặt" if now >= end_at(day) else "Chưa điểm danh"
    starts = datetime.combine(day.day, day.starts, business_timezone())
    return "Đi muộn" if mark.marked_at > starts else "Có mặt"


def report_rows(organization_id, period, class_name="", student_id=None):
    query = select(ClassroomMark, ClassroomDay).join(ClassroomDay)
    query = query.where(ClassroomMark.organization_id == organization_id,
                        ClassroomMark.day.between(period.start, period.end))
    if class_name:
        query = query.where(ClassroomMark.class_name == class_name)
    if student_id is not None:
        query = query.where(ClassroomMark.student_id == student_id)
    return query.order_by(ClassroomMark.day.desc(), ClassroomMark.code)


def totals(today_rows, month_rows, now):
    today = Counter(mark_status(mark, day, now) for mark, day in today_rows)
    closed = present = 0
    daily, monthly = Counter(), Counter()
    for mark, day in month_rows:
        key = day.day.isoformat()
        daily[key] += bool(mark.marked_at)
        monthly[key[:7]] += bool(mark.marked_at)
        if now >= end_at(day):
            closed += 1
            present += bool(mark.marked_at)
    return today, daily, monthly, round(present * 100 / closed, 1) if closed else None
