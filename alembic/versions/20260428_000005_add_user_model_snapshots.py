"""Add user_model_snapshots table.

Revision ID: 20260428_000005
Revises: 20260428_000004
Create Date: 2026-04-28
"""

from alembic import op
import sqlalchemy as sa


revision = "20260428_000005"
down_revision = "20260428_000004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_model_snapshots",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("date", sa.String(), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("completion_rate", sa.Float(), nullable=True),
        sa.Column("total_planned", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_completed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("avg_overrun_pct", sa.Float(), nullable=True),
        sa.Column("tasks_with_actuals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("chronic_defer_task_ids", sa.String(), nullable=False, server_default="[]"),
        sa.Column("total_deferrals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("low_energy_slots", sa.String(), nullable=False, server_default="[]"),
        sa.Column("avg_energy_level", sa.Float(), nullable=True),
        sa.Column("top_failure_reasons", sa.String(), nullable=False, server_default="{}"),
        sa.Column("main_failure_reason", sa.String(), nullable=True),
        sa.Column("reflection_keywords", sa.String(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.String(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("user_model_snapshots")
