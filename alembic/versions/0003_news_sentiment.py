"""Keep headline sentiment with the news item.

Revision ID: 0003_news_sentiment
Revises: 0002_title_external_id
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_news_sentiment"
down_revision: Union[str, None] = "0002_title_external_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("news_items", sa.Column("sentiment_score", sa.Numeric(8, 4), nullable=True))
    op.add_column("news_items", sa.Column("sentiment_reason", sa.Text(), nullable=True))
    op.add_column("news_items", sa.Column("sentiment_model", sa.String(length=64), nullable=True))
    op.add_column(
        "news_items",
        sa.Column("sentiment_prompt_version", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "news_items",
        sa.Column("sentiment_scored_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "news_items_sentiment_score_range",
        "news_items",
        "sentiment_score IS NULL OR (sentiment_score >= -1 AND sentiment_score <= 1)",
    )


def downgrade() -> None:
    op.drop_constraint("news_items_sentiment_score_range", "news_items", type_="check")
    op.drop_column("news_items", "sentiment_scored_at")
    op.drop_column("news_items", "sentiment_prompt_version")
    op.drop_column("news_items", "sentiment_model")
    op.drop_column("news_items", "sentiment_reason")
    op.drop_column("news_items", "sentiment_score")
