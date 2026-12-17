"""Student attendance and restricted manager session."""

import sqlalchemy as sa
from alembic import op

revision = "84b2d010af02"
down_revision = "71e76d2bc508"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("active_sessions", sa.Column("classroom_day", sa.Date()))
    op.create_table(
        "students",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("class_name", sa.String(100), nullable=False),
        sa.Column("registered_on", sa.Date(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("face_reference", sa.LargeBinary()),
        sa.Column("face_revision", sa.Uuid()),
        sa.Column("face_model", sa.String(100)),
        sa.Column("face_pipeline", sa.String(40)),
        sa.Column("consent_at", sa.DateTime(timezone=True)),
    )
    for table, key in (("classroom_settings", sa.Column("id", sa.Integer(), primary_key=True)),
                       ("classroom_days", sa.Column("day", sa.Date(), primary_key=True))):
        op.create_table(table, key, sa.Column("starts", sa.Time(), nullable=False),
                        sa.Column("ends", sa.Time(), nullable=False))
    op.create_table(
        "classroom_marks",
        sa.Column("day", sa.Date(), sa.ForeignKey("classroom_days.day"), primary_key=True),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("students.id"), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("class_name", sa.String(100), nullable=False),
        sa.Column("marked_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    for name in ("classroom_settings", "classroom_days", "students"):
        table = sa.table(name, sa.column("id" if name != "classroom_days" else "day"))
        if op.get_bind().execute(sa.select(table).limit(1)).first():
            raise RuntimeError("Cannot downgrade while student attendance data exists.")
    for name in ("classroom_marks", "classroom_days", "classroom_settings", "students"):
        op.drop_table(name)
    op.drop_column("active_sessions", "classroom_day")
