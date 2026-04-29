"""Add daily state signals table."""

from alembic import op
import sqlalchemy as sa


revision = "20260427_000002"
down_revision = "93b17bfbff89"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("daily_state_signals"):
        op.create_table(
            "daily_state_signals",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("date", sa.String(), nullable=False),
            sa.Column("source", sa.String(), nullable=False),
            sa.Column("mood_label", sa.String(), nullable=True),
            sa.Column("energy_level", sa.Integer(), nullable=True),
            sa.Column("stress_level", sa.Integer(), nullable=True),
            sa.Column("raw_text", sa.String(), nullable=False),
            sa.Column("created_at", sa.String(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("daily_state_signals"):
        op.drop_table("daily_state_signals")
