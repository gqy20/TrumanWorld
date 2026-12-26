"""Private versioned personal learning records."""

import sqlalchemy as sa
from alembic import op

revision = "20261226_000002"
down_revision = "20261226_000001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agent_growth",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("simulation_runs.id"), nullable=False),
        sa.Column("agent_id", sa.String(64), sa.ForeignKey("agents.id"), nullable=False),
        sa.Column("tick_no", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("topic", sa.String(64), nullable=False),
        sa.Column("source_event_id", sa.String(64), sa.ForeignKey("events.id"), nullable=False),
        sa.Column("previous_id", sa.String(36)),
        sa.Column("details", sa.JSON(), nullable=False),
    )
    op.create_index(
        "ix_growth_revision",
        "agent_growth",
        ["run_id", "agent_id", "kind", "topic", "tick_no"],
        unique=True,
    )


def downgrade():
    op.drop_table("agent_growth")
