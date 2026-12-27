"""Store bilingual news summaries and model usage.

Revision ID: 0018_bilingual_news_summaries
Revises: 0017_additional_anime_sources
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_bilingual_news_summaries"
down_revision: str | None = "0017_additional_anime_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "news_summaries",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "article_id",
            sa.Integer(),
            sa.ForeignKey("anime_news_items.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("canonical_url", sa.Text(), nullable=False, unique=True),
        sa.Column("source", sa.String(120), nullable=False),
        sa.Column("license", sa.String(32), nullable=True),
        sa.Column("source_text", sa.Text(), nullable=True),
        sa.Column("summary_uk", sa.Text(), nullable=True),
        sa.Column("summary_en", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("model", sa.String(100), nullable=True),
        sa.Column("prompt_version", sa.String(32), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(120), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="news_summaries_status",
        ),
        sa.CheckConstraint("attempts >= 0", name="news_summaries_attempts"),
    )
    op.create_table(
        "news_summary_usage",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("canonical_url", sa.Text(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("budget_day", sa.Date(), nullable=False),
        sa.Column("finished_day", sa.Date(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("reserved_cost_nano", sa.BigInteger(), nullable=False),
        sa.Column("charged_cost_nano", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.String(120), nullable=True),
    )
    op.create_index("ix_news_summary_usage_budget_day", "news_summary_usage", ["budget_day"])
    op.create_index("ix_news_summary_usage_finished_day", "news_summary_usage", ["finished_day"])


def downgrade() -> None:
    op.drop_table("news_summary_usage")
    op.drop_table("news_summaries")
