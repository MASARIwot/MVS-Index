"""Store other production companies and admin-confirmed AniList studio mappings.

Revision ID: 0015_anilist_studio_mappings
Revises: 0014_title_details
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0015_anilist_studio_mappings"
down_revision: str | None = "0014_title_details"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "title_details",
        sa.Column("other_studios", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.create_table(
        "anilist_studio_tickers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("anilist_studio_id", sa.Integer(), nullable=False),
        sa.Column("studio_name", sa.String(200), nullable=False),
        sa.Column(
            "ticker_id",
            sa.Integer(),
            sa.ForeignKey("tickers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "confirmed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("anilist_studio_id", "ticker_id"),
        sa.CheckConstraint("anilist_studio_id > 0", name="anilist_studio_tickers_studio_positive"),
    )
    op.create_index("ix_anilist_studio_tickers_ticker_id", "anilist_studio_tickers", ["ticker_id"])


def downgrade() -> None:
    op.drop_index("ix_anilist_studio_tickers_ticker_id", table_name="anilist_studio_tickers")
    op.drop_table("anilist_studio_tickers")
    op.drop_column("title_details", "other_studios")
