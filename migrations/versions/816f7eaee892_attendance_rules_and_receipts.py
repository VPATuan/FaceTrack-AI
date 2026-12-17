"""Attendance rules and receipts

Revision ID: 816f7eaee892
Revises: 3a249c8a44b9
Create Date: 2026-12-10 01:43:03.627535

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '816f7eaee892'
down_revision = '3a249c8a44b9'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('work_schedules', sa.Column('lunch_start_local', sa.Time()))
    op.add_column('work_schedules', sa.Column(
        'lunch_end_local', sa.Time(), sa.CheckConstraint(
            "(lunch_start_local IS NULL AND lunch_end_local IS NULL) OR "
            "(lunch_start_local IS NOT NULL AND lunch_end_local IS NOT NULL AND "
            "start_local <= lunch_start_local AND lunch_start_local < lunch_end_local "
            "AND lunch_end_local <= end_local)",
            name=op.f('ck_work_schedules_lunch_period'),
        ),
    ))
    with op.batch_alter_table('attendance_days') as batch_op:
        batch_op.alter_column('schedule_id', existing_type=sa.Integer(), nullable=True)

    op.create_table('calendar_exceptions',
    sa.Column('work_date', sa.Date(), nullable=False),
    sa.Column('label', sa.String(length=160), nullable=False),
    sa.Column('created_by_user_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], name=op.f('fk_calendar_exceptions_created_by_user_id_users')),
    sa.PrimaryKeyConstraint('work_date', name=op.f('pk_calendar_exceptions'))
    )
    op.create_table('attendance_requests',
    sa.Column('employee_id', sa.Integer(), nullable=False),
    sa.Column('request_key', sa.Uuid(), nullable=False),
    sa.Column('action', sa.String(length=9), nullable=False),
    sa.Column('session_digest', sa.String(length=64), nullable=False),
    sa.Column('attendance_day_id', sa.Integer(), nullable=False),
    sa.Column('recorded_at_utc', sa.DateTime(timezone=True), nullable=False),
    sa.Column('similarity', sa.Float(), nullable=False),
    sa.CheckConstraint("action IN ('check-in', 'check-out')", name=op.f('ck_attendance_requests_action')),
    sa.ForeignKeyConstraint(['attendance_day_id'], ['attendance_days.id'], name=op.f('fk_attendance_requests_attendance_day_id_attendance_days')),
    sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], name=op.f('fk_attendance_requests_employee_id_employees')),
    sa.PrimaryKeyConstraint('employee_id', 'request_key', name=op.f('pk_attendance_requests'))
    )
def downgrade():
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM attendance_days WHERE schedule_id IS NULL LIMIT 1"
    )).first():
        raise RuntimeError("Existing attendance uses the built-in schedule.")
    op.drop_table('attendance_requests')
    op.drop_table('calendar_exceptions')
    with op.batch_alter_table('attendance_days') as batch_op:
        batch_op.alter_column('schedule_id', existing_type=sa.Integer(), nullable=False)
    op.drop_column('work_schedules', 'lunch_end_local')
    op.drop_column('work_schedules', 'lunch_start_local')
