"""Add ledger_entries and migrate agent cash to integer cents (Economy M1).

Revision ID: 20261006_000001
Revises: 20260803_000001
Create Date: 2026-10-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261006_000001"
down_revision = "20260803_000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("simulation_runs.id"), nullable=False),
        sa.Column("tick_no", sa.Integer, nullable=False, server_default="0"),
        sa.Column("from_account", sa.String(80), nullable=False),
        sa.Column("to_account", sa.String(80), nullable=False),
        sa.Column("amount_cents", sa.Integer, nullable=False),
        sa.Column("reason", sa.String(50), nullable=False),
        sa.Column("ref_type", sa.String(30), nullable=True),
        sa.Column("ref_id", sa.String(64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index(
        "ix_ledger_entries_run_id_tick_no",
        "ledger_entries",
        ["run_id", "tick_no"],
    )
    op.create_index(
        "ix_ledger_entries_run_id_from_account",
        "ledger_entries",
        ["run_id", "from_account"],
    )
    op.create_index(
        "ix_ledger_entries_run_id_to_account",
        "ledger_entries",
        ["run_id", "to_account"],
    )

    op.add_column("agent_economic_states", sa.Column("cash_cents", sa.Integer, nullable=True))
    op.execute(
        "UPDATE agent_economic_states "
        "SET cash_cents = CAST(ROUND(COALESCE(cash, 0) * 100) AS INTEGER)"
    )
    op.alter_column("agent_economic_states", "cash_cents", existing_type=sa.Integer, nullable=False)
    op.drop_column("agent_economic_states", "cash")


def downgrade() -> None:
    op.add_column("agent_economic_states", sa.Column("cash", sa.Float, nullable=True))
    op.execute("UPDATE agent_economic_states SET cash = cash_cents / 100.0")
    op.drop_column("agent_economic_states", "cash_cents")
    op.drop_index("ix_ledger_entries_run_id_to_account", table_name="ledger_entries")
    op.drop_index("ix_ledger_entries_run_id_from_account", table_name="ledger_entries")
    op.drop_index("ix_ledger_entries_run_id_tick_no", table_name="ledger_entries")
    op.drop_table("ledger_entries")
