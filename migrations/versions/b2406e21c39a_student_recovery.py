"""Student trash and detached attendance history."""

from alembic import op
import sqlalchemy as sa

revision = "b2406e21c39a"
down_revision = "f54af8010bc1"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("students", table_kwargs={"sqlite_autoincrement": True}) as batch:
        batch.add_column(sa.Column("deleted_at_utc", sa.DateTime(timezone=True)))
        batch.add_column(sa.Column("deleted_by_user_id", sa.Integer()))
        batch.drop_constraint("uq_students_organization_id", type_="unique")
        batch.create_foreign_key(op.f("fk_students_deleted_by_user_id_users"),
                                 "users", ["deleted_by_user_id"], ["id"])
    op.create_index("uq_students_live_code", "students", ["organization_id", "code"], unique=True,
                    sqlite_where=sa.text("deleted_at_utc IS NULL"), postgresql_where=sa.text("deleted_at_utc IS NULL"))
    op.create_table(
        "classroom_marks_recovery",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("student_id", sa.Integer()),
        sa.Column("code", sa.String(40)),
        sa.Column("name", sa.String(160)),
        sa.Column("class_name", sa.String(100), nullable=False),
        sa.Column("marked_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_classroom_marks")),
        sa.UniqueConstraint("organization_id", "day", "student_id", name=op.f("uq_classroom_marks_organization_id")),
        sa.ForeignKeyConstraint(["organization_id", "day"], ["classroom_days.organization_id", "classroom_days.day"],
                                name=op.f("fk_classroom_marks_organization_id_classroom_days")),
        sa.ForeignKeyConstraint(["organization_id", "student_id"], ["students.organization_id", "students.id"],
                                name=op.f("fk_classroom_marks_organization_id_students")),
    )
    op.execute("""
        INSERT INTO classroom_marks_recovery (organization_id, day, student_id, code, name, class_name, marked_at)
        SELECT organization_id, day, student_id, code, name, class_name, marked_at FROM classroom_marks
    """)
    op.drop_table("classroom_marks")
    op.rename_table("classroom_marks_recovery", "classroom_marks")


def downgrade():
    raise RuntimeError("Detached attendance rows cannot be linked back. Use a verified backup for rollback.")
