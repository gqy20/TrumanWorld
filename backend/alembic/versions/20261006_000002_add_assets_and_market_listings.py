"""Add assets and market_listings tables (Economy M2).

Revision ID: 20261006_000002
Revises: 20261006_000001
Create Date: 2026-10-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261006_000002"
down_revision = "20261006_000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("simulation_runs.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("owner_agent_id", sa.String(64), sa.ForeignKey("agents.id"), nullable=True),
        sa.Column("location_id", sa.String(64), sa.ForeignKey("locations.id"), nullable=True),
        sa.Column("attributes", sa.JSON, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("acquired_tick", sa.Integer, nullable=True),
        sa.Column("acquisition_reason", sa.String(30), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_assets_run_id", "assets", ["run_id"])
    op.create_index("ix_assets_run_id_owner", "assets", ["run_id", "owner_agent_id"])
    op.create_index("ix_assets_run_id_kind", "assets", ["run_id", "kind"])

    op.create_table(
        "market_listings",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("simulation_runs.id"), nullable=False),
        sa.Column("asset_id", sa.String(64), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("seller_agent_id", sa.String(64), sa.ForeignKey("agents.id"), nullable=False),
        sa.Column("asking_price_cents", sa.Integer, nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("created_tick", sa.Integer, nullable=False, server_default="0"),
        sa.Column("sold_tick", sa.Integer, nullable=True),
        sa.Column("sold_price_cents", sa.Integer, nullable=True),
        sa.Column("buyer_agent_id", sa.String(64), sa.ForeignKey("agents.id"), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index("ix_market_listings_run_id_status", "market_listings", ["run_id", "status"])
    op.create_index("ix_market_listings_run_id_asset", "market_listings", ["run_id", "asset_id"])


def downgrade() -> None:
    op.drop_index("ix_market_listings_run_id_asset", table_name="market_listings")
    op.drop_index("ix_market_listings_run_id_status", table_name="market_listings")
    op.drop_table("market_listings")
    op.drop_index("ix_assets_run_id_kind", table_name="assets")
    op.drop_index("ix_assets_run_id_owner", table_name="assets")
    op.drop_index("ix_assets_run_id", table_name="assets")
    op.drop_table("assets")
