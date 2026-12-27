"""Ephemeral run-scoped control leases. Never copy these to forks."""

import sqlalchemy as sa
from alembic import op

revision = "20261227_000001"
down_revision = "20261226_000002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "play_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(36),
            sa.ForeignKey("simulation_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("agent_id", sa.String(64)),
        sa.Column("expires", sa.Integer, nullable=False),
        sa.Column("queued_tick", sa.Integer),
        sa.Column("action", sa.JSON),
    )
    op.create_index("ix_play_run_actor", "play_sessions", ["run_id", "agent_id"], unique=True)


def downgrade():
    op.drop_table("play_sessions")
