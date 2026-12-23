"""Store current anime headlines separately from ticker news.

Revision ID: 0008_anime_news
Revises: 0007_digest_status
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_anime_news"
down_revision: Union[str, None] = "0007_digest_status"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "anime_news_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("headline", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("url", name="anime_news_items_url_key"),
    )
    op.create_index(
        "anime_news_items_published_at_idx",
        "anime_news_items",
        ["published_at"],
    )


def downgrade() -> None:
    op.drop_index("anime_news_items_published_at_idx", table_name="anime_news_items")
    op.drop_table("anime_news_items")
