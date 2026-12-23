"""Store digest status, stale flag, and currency with each language body.

Revision ID: 0007_digest_status
Revises: 0006_studio_tickers
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_digest_status"
down_revision: Union[str, None] = "0006_studio_tickers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "digests",
        sa.Column("status", sa.String(length=16), nullable=False, server_default="ready"),
    )
    op.add_column(
        "digests",
        sa.Column("stale", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("digests", sa.Column("currency", sa.String(length=8), nullable=True))
    op.create_check_constraint(
        "digests_status",
        "digests",
        "status IN ('ready', 'unavailable')",
    )
    op.create_check_constraint(
        "digests_language",
        "digests",
        "language IN ('en', 'uk')",
    )
    op.alter_column("digests", "status", server_default=None)
    op.alter_column("digests", "stale", server_default=None)


def downgrade() -> None:
    op.drop_constraint("digests_language", "digests", type_="check")
    op.drop_constraint("digests_status", "digests", type_="check")
    op.drop_column("digests", "currency")
    op.drop_column("digests", "stale")
    op.drop_column("digests", "status")
