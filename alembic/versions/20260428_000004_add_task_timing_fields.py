"""Add task timing and recurrence fields.

Revision ID: 20260428_000004
Revises: 20260427_000003
Create Date: 2026-04-28
"""

from alembic import op
import sqlalchemy as sa


revision = "20260428_000004"
down_revision = "20260427_000003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("tasks")}

    if "start_at" not in columns:
        op.add_column("tasks", sa.Column("start_at", sa.String(), nullable=True))
    if "time_zone" not in columns:
        op.add_column("tasks", sa.Column("time_zone", sa.String(), nullable=True))
    if "repeat_flag" not in columns:
        op.add_column("tasks", sa.Column("repeat_flag", sa.String(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("tasks")}

    if "repeat_flag" in columns:
        op.drop_column("tasks", "repeat_flag")
    if "time_zone" in columns:
        op.drop_column("tasks", "time_zone")
    if "start_at" in columns:
        op.drop_column("tasks", "start_at")
