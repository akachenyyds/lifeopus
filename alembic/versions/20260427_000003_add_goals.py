"""Add goals table.

Revision ID: 20260427_000003
Revises: 20260427_000002
Create Date: 2026-04-27
"""

from alembic import op
import sqlalchemy as sa

revision = "20260427_000003"
down_revision = "20260427_000002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "goals" in inspector.get_table_names():
        return

    op.create_table(
        "goals",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("priority", sa.String(), nullable=False),
        sa.Column("target_date", sa.String(), nullable=True),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("parent_goal_id", sa.String(), nullable=True),
        sa.Column("linked_task_ids", sa.String(), nullable=True),
        sa.Column("milestones", sa.String(), nullable=True),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "goals" in inspector.get_table_names():
        op.drop_table("goals")
