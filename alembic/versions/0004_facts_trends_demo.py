"""Store checkable facts, mention trends, and demo journal fields.

Revision ID: 0004_facts_trends_demo
Revises: 0003_news_sentiment
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_facts_trends_demo"
down_revision: Union[str, None] = "0003_news_sentiment"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ticker_facts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "ticker_id",
            sa.Integer(),
            sa.ForeignKey("tickers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("session_date", sa.Date(), nullable=False),
        sa.Column("close", sa.Numeric(18, 6), nullable=False),
        sa.Column("volume", sa.Numeric(20, 2), nullable=True),
        sa.Column("day_change", sa.Numeric(18, 8), nullable=True),
        sa.Column("period_change", sa.Numeric(18, 8), nullable=True),
        sa.Column("period_sessions", sa.Integer(), nullable=False),
        sa.Column("news_sentiment", sa.Numeric(8, 4), nullable=True),
        sa.Column("news_headline_count", sa.Integer(), nullable=False),
        sa.Column("vs_index", sa.Numeric(18, 8), nullable=True),
        sa.UniqueConstraint("ticker_id", "session_date"),
    )
    op.create_table(
        "mention_trends",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("subject_kind", sa.String(length=16), nullable=False),
        sa.Column(
            "title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "ticker_id",
            sa.Integer(),
            sa.ForeignKey("tickers.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("previous_date", sa.Date(), nullable=True),
        sa.Column("previous_value", sa.Numeric(18, 4), nullable=True),
        sa.Column("current_value", sa.Numeric(18, 4), nullable=False),
        sa.Column("mention_change", sa.Numeric(18, 8), nullable=True),
        sa.Column("price_change", sa.Numeric(18, 8), nullable=True),
        sa.Column("history_status", sa.String(length=16), nullable=False),
        sa.UniqueConstraint(
            "subject_kind",
            "title_id",
            "ticker_id",
            "source",
            "as_of_date",
            name="mention_trends_subject_source_date_key",
        ),
    )
    op.create_unique_constraint(
        "demo_trend_calls_ticker_id_session_date_key",
        "demo_trend_calls",
        ["ticker_id", "session_date"],
    )
    op.create_check_constraint(
        "demo_trend_calls_direction",
        "demo_trend_calls",
        "direction IN ('up', 'flat', 'down')",
    )
    op.create_check_constraint(
        "demo_trend_calls_mode",
        "demo_trend_calls",
        "mode IN ('full', 'price_only', 'insufficient')",
    )
    op.create_check_constraint(
        "demo_trend_calls_outcome",
        "demo_trend_calls",
        "outcome IS NULL OR outcome IN ('up', 'flat', 'down')",
    )
    op.add_column(
        "demo_trend_calls",
        sa.Column("outcome_return", sa.Numeric(18, 8), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("demo_trend_calls", "outcome_return")
    op.drop_constraint("demo_trend_calls_outcome", "demo_trend_calls", type_="check")
    op.drop_constraint("demo_trend_calls_mode", "demo_trend_calls", type_="check")
    op.drop_constraint("demo_trend_calls_direction", "demo_trend_calls", type_="check")
    op.drop_constraint(
        "demo_trend_calls_ticker_id_session_date_key",
        "demo_trend_calls",
        type_="unique",
    )
    op.drop_table("mention_trends")
    op.drop_table("ticker_facts")
