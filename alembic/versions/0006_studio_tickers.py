"""Store admin-owned studio-to-ticker links.

Revision ID: 0006_studio_tickers
Revises: 0005_calendar_kinds
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_studio_tickers"
down_revision: Union[str, None] = "0005_calendar_kinds"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "studio_tickers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("studio_id", sa.Integer(), sa.ForeignKey("studios.id"), nullable=False),
        sa.Column("ticker_id", sa.Integer(), sa.ForeignKey("tickers.id"), nullable=False),
        sa.UniqueConstraint("studio_id", "ticker_id"),
    )
    op.create_index("studio_tickers_ticker_id_idx", "studio_tickers", ["ticker_id"])
    op.create_index("title_tickers_ticker_id_idx", "title_tickers", ["ticker_id"])


def downgrade() -> None:
    op.drop_index("title_tickers_ticker_id_idx", table_name="title_tickers")
    op.drop_index("studio_tickers_ticker_id_idx", table_name="studio_tickers")
    op.drop_table("studio_tickers")
