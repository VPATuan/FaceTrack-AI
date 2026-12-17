"""Organization-scoped classrooms and system owner."""

from alembic import op
import sqlalchemy as sa

revision = "f54af8010bc1"
down_revision = "84b2d010af02"
branch_labels = None
depends_on = None


def upgrade():
    org = op.create_table("organizations", sa.Column("id", sa.Integer(), primary_key=True),
                          sa.Column("name", sa.String(120), nullable=False, unique=True))
    op.bulk_insert(org, [{"id": 1, "name": "Đơn vị mặc định"}])
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("organization_id", sa.Integer()))
        batch.add_column(sa.Column("display_name", sa.String(160)))
        batch.add_column(sa.Column("is_super_admin", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("last_login_utc", sa.DateTime(timezone=True)))
        batch.create_foreign_key(op.f("fk_users_organization_id_organizations"),
                                 "organizations", ["organization_id"], ["id"])
        batch.create_check_constraint(op.f("ck_users_owner_active"),
                                      "NOT is_super_admin OR (role = 'admin' AND is_active)")
    op.execute("UPDATE users SET organization_id = 1, display_name = username_normalized WHERE role = 'admin'")
    op.execute("UPDATE users SET is_super_admin = true WHERE role = 'admin' AND is_active AND username_normalized = 'local-admin'")
    op.create_index("uq_users_single_owner", "users", ["is_super_admin"], unique=True,
                    sqlite_where=sa.text("is_super_admin"), postgresql_where=sa.text("is_super_admin"))
    with op.batch_alter_table("active_sessions") as batch:
        batch.add_column(sa.Column("organization_id", sa.Integer()))
        batch.create_foreign_key(op.f("fk_active_sessions_organization_id_organizations"),
                                 "organizations", ["organization_id"], ["id"])
    op.execute("UPDATE active_sessions SET organization_id = 1 WHERE user_id IN (SELECT id FROM users WHERE role = 'admin')")
    op.add_column("students", sa.Column("organization_id", sa.Integer()))
    op.execute("UPDATE students SET organization_id = 1")
    with op.batch_alter_table("students") as batch:
        batch.alter_column("organization_id", existing_type=sa.Integer(), nullable=False)
        batch.drop_constraint("uq_students_code", type_="unique")
        batch.create_unique_constraint(op.f("uq_students_organization_id"), ["organization_id", "code"])
        batch.create_unique_constraint("uq_student_organization_id", ["organization_id", "id"])
        batch.create_foreign_key(op.f("fk_students_organization_id_organizations"),
                                 "organizations", ["organization_id"], ["id"])
    op.add_column("classroom_settings", sa.Column("organization_id", sa.Integer()))
    op.execute("UPDATE classroom_settings SET organization_id = 1")
    with op.batch_alter_table("classroom_settings") as batch:
        batch.drop_constraint("pk_classroom_settings", type_="primary")
        batch.drop_column("id")
        batch.alter_column("organization_id", existing_type=sa.Integer(), nullable=False)
        batch.create_primary_key("pk_classroom_settings", ["organization_id"])
        batch.create_foreign_key(op.f("fk_classroom_settings_organization_id_organizations"),
                                 "organizations", ["organization_id"], ["id"])
    op.add_column("classroom_days", sa.Column("organization_id", sa.Integer()))
    op.execute("UPDATE classroom_days SET organization_id = 1")
    with op.batch_alter_table("classroom_days") as batch:
        batch.drop_constraint("pk_classroom_days", type_="primary")
        batch.alter_column("organization_id", existing_type=sa.Integer(), nullable=False)
        batch.create_primary_key("pk_classroom_days", ["organization_id", "day"])
        batch.create_foreign_key(op.f("fk_classroom_days_organization_id_organizations"),
                                 "organizations", ["organization_id"], ["id"])
    op.add_column("classroom_marks", sa.Column("organization_id", sa.Integer()))
    op.execute("UPDATE classroom_marks SET organization_id = 1")
    with op.batch_alter_table("classroom_marks") as batch:
        batch.drop_constraint("pk_classroom_marks", type_="primary")
        batch.drop_constraint("fk_classroom_marks_day_classroom_days", type_="foreignkey")
        batch.drop_constraint("fk_classroom_marks_student_id_students", type_="foreignkey")
        batch.alter_column("organization_id", existing_type=sa.Integer(), nullable=False)
        batch.create_primary_key("pk_classroom_marks", ["organization_id", "day", "student_id"])
        batch.create_foreign_key(op.f("fk_classroom_marks_organization_id_classroom_days"),
                                 "classroom_days", ["organization_id", "day"], ["organization_id", "day"])
        batch.create_foreign_key(op.f("fk_classroom_marks_organization_id_students"),
                                 "students", ["organization_id", "student_id"], ["organization_id", "id"])


def downgrade():
    raise RuntimeError("Organization migration preserves scoped records. Restore a verified pre-migration backup if needed.")
