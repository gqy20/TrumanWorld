"""Private, content-free reactor diagnostics."""

import sqlalchemy as sa
from alembic import op

revision = "20261226_000001"
down_revision = "20261220_000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("llm_calls", sa.Column("decision_report", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_calls", "decision_report")
