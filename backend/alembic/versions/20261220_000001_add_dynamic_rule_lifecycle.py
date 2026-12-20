"""Add per-run dynamic rule proposal and overlay lifecycle tables.

Revision ID: 20261220_000001
Revises: 20261006_000002
Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261220_000001"
down_revision = "20261006_000002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rule_proposals",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("simulation_runs.id"), nullable=False),
        sa.Column("proposer_agent_id", sa.String(64), sa.ForeignKey("agents.id"), nullable=True),
        sa.Column("source_event_id", sa.String(64), sa.ForeignKey("events.id"), nullable=True),
        sa.Column("template_id", sa.String(50), nullable=False),
        sa.Column("parameters", sa.JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("scope", sa.JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("risk_level", sa.String(20), nullable=False, server_default="low"),
        sa.Column("priority", sa.Integer, nullable=False, server_default="0"),
        sa.Column("status", sa.String(30), nullable=False, server_default="draft"),
        sa.Column("requested_start_tick", sa.Integer, nullable=False, server_default="0"),
        sa.Column("requested_end_tick", sa.Integer, nullable=True),
        sa.Column("created_tick", sa.Integer, nullable=False, server_default="0"),
        sa.Column("reviewed_tick", sa.Integer, nullable=True),
        sa.Column("reviewed_by_type", sa.String(30), nullable=True),
        sa.Column("reviewed_by_id", sa.String(100), nullable=True),
        sa.Column("review_reason", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_rule_proposals_run_id_status", "rule_proposals", ["run_id", "status"])
    op.create_index(
        "ix_rule_proposals_run_id_created_tick", "rule_proposals", ["run_id", "created_tick"]
    )
    op.create_index("ix_rule_proposals_proposer_agent_id", "rule_proposals", ["proposer_agent_id"])

    op.create_table(
        "rule_overlays",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("simulation_runs.id"), nullable=False),
        sa.Column("proposal_id", sa.String(64), sa.ForeignKey("rule_proposals.id"), nullable=True),
        sa.Column("source_event_id", sa.String(64), sa.ForeignKey("events.id"), nullable=True),
        sa.Column("template_id", sa.String(50), nullable=False),
        sa.Column("parameters", sa.JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("scope", sa.JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("status", sa.String(30), nullable=False, server_default="approved"),
        sa.Column("risk_level", sa.String(20), nullable=False, server_default="low"),
        sa.Column("priority", sa.Integer, nullable=False, server_default="0"),
        sa.Column("start_tick", sa.Integer, nullable=False, server_default="0"),
        sa.Column("end_tick", sa.Integer, nullable=True),
        sa.Column("approved_by_type", sa.String(30), nullable=True),
        sa.Column("approved_by_id", sa.String(100), nullable=True),
        sa.Column("activated_tick", sa.Integer, nullable=True),
        sa.Column("revoked_tick", sa.Integer, nullable=True),
        sa.Column("revoke_reason", sa.String(500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_rule_overlays_run_id_status", "rule_overlays", ["run_id", "status"])
    op.create_index(
        "ix_rule_overlays_run_id_ticks", "rule_overlays", ["run_id", "start_tick", "end_tick"]
    )
    op.create_index("ix_rule_overlays_run_id_template", "rule_overlays", ["run_id", "template_id"])

    op.create_table(
        "rule_decision_logs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("simulation_runs.id"), nullable=False),
        sa.Column("proposal_id", sa.String(64), sa.ForeignKey("rule_proposals.id"), nullable=True),
        sa.Column("overlay_id", sa.String(64), sa.ForeignKey("rule_overlays.id"), nullable=True),
        sa.Column("tick_no", sa.Integer, nullable=False, server_default="0"),
        sa.Column("decision", sa.String(30), nullable=False),
        sa.Column("actor_type", sa.String(30), nullable=False),
        sa.Column("actor_id", sa.String(100), nullable=True),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("metadata", sa.JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index(
        "ix_rule_decision_logs_run_id_tick_no", "rule_decision_logs", ["run_id", "tick_no"]
    )
    op.create_index("ix_rule_decision_logs_proposal_id", "rule_decision_logs", ["proposal_id"])
    op.create_index("ix_rule_decision_logs_overlay_id", "rule_decision_logs", ["overlay_id"])


def downgrade() -> None:
    op.drop_index("ix_rule_decision_logs_overlay_id", table_name="rule_decision_logs")
    op.drop_index("ix_rule_decision_logs_proposal_id", table_name="rule_decision_logs")
    op.drop_index("ix_rule_decision_logs_run_id_tick_no", table_name="rule_decision_logs")
    op.drop_table("rule_decision_logs")
    op.drop_index("ix_rule_overlays_run_id_template", table_name="rule_overlays")
    op.drop_index("ix_rule_overlays_run_id_ticks", table_name="rule_overlays")
    op.drop_index("ix_rule_overlays_run_id_status", table_name="rule_overlays")
    op.drop_table("rule_overlays")
    op.drop_index("ix_rule_proposals_proposer_agent_id", table_name="rule_proposals")
    op.drop_index("ix_rule_proposals_run_id_created_tick", table_name="rule_proposals")
    op.drop_index("ix_rule_proposals_run_id_status", table_name="rule_proposals")
    op.drop_table("rule_proposals")
