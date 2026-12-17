"""Attendance kiosk and optional portal accounts."""

from alembic import op
import sqlalchemy as sa


revision = "71e76d2bc508"
down_revision = "816f7eaee892"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("employees") as batch:
        batch.alter_column("user_id", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("department", sa.String(120)))
        batch.add_column(sa.Column("contact", sa.String(160)))
        batch.add_column(sa.Column("kiosk_enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")))
    op.add_column("face_profiles", sa.Column("kiosk_consent_at_utc", sa.DateTime(timezone=True)))
    op.create_table(
        "kiosk_devices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("pairing_digest", sa.String(64), unique=True),
        sa.Column("pairing_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("token_digest", sa.String(64), unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    employees = sa.table("employees", sa.column("user_id"))
    if op.get_bind().execute(sa.select(employees.c.user_id).where(employees.c.user_id.is_(None)).limit(1)).first():
        raise RuntimeError("Cannot downgrade while employees without portal accounts exist.")
    op.drop_table("kiosk_devices")
    with op.batch_alter_table("face_profiles") as batch:
        batch.drop_column("kiosk_consent_at_utc")
    with op.batch_alter_table("employees") as batch:
        batch.drop_column("kiosk_enabled")
        batch.drop_column("contact")
        batch.drop_column("department")
        batch.alter_column("user_id", existing_type=sa.Integer(), nullable=False)
