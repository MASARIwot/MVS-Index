"""Store Media Arts Database and Japanese Wikipedia records.

Revision ID: 0018_japanese_anime_sources
Revises: 0017_additional_anime_sources
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0018_japanese_anime_sources"
down_revision: str | None = "0017_additional_anime_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "japanese_source_records",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column(
            "lookup_title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("anchor", sa.String(64), nullable=True),
        sa.Column("external_id", sa.String(128), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(64), nullable=True),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("titles", JSONB(), nullable=False),
        sa.Column("creators", JSONB(), nullable=False),
        sa.Column("publishers", JSONB(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("original", JSONB(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source IN ('madb', 'jawikipedia')",
            name="japanese_source_records_source",
        ),
        sa.CheckConstraint(
            "(status = 'matched' AND title_id IS NOT NULL AND title_id = lookup_title_id"
            " AND external_id IS NOT NULL AND url IS NOT NULL)"
            " OR (status IN ('unmatched', 'ambiguous') AND title_id IS NULL)",
            name="japanese_source_records_mapping",
        ),
    )
    op.create_index(
        "ix_japanese_source_records_lookup_title_id",
        "japanese_source_records",
        ["lookup_title_id"],
    )
    op.create_index("ix_japanese_source_records_title_id", "japanese_source_records", ["title_id"])
    op.create_index(
        "ix_japanese_source_records_source_external",
        "japanese_source_records",
        ["source", "external_id"],
    )


def downgrade() -> None:
    op.drop_table("japanese_source_records")
    for table, column in (
        ("source_collections", "collector"),
        ("source_status", "provider"),
    ):
        op.execute(f"DELETE FROM {table} WHERE {column} IN ('madb', 'jawikipedia')")
