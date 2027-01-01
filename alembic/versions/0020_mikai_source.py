"""Store Mikai localization, its popularity series, and admin localization overrides.

Revision ID: 0020_mikai_source
Revises: 0019_japanese_anime_sources
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0020_mikai_source"
down_revision: str | None = "0019_japanese_anime_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _title_key() -> sa.Column:
    return sa.Column(
        "title_id",
        sa.Integer(),
        sa.ForeignKey("titles.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
    )


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table(
        "mikai_records",
        _title_key(),
        sa.Column("anchor", sa.String(64), nullable=True),
        sa.Column("mikai_id", sa.BigInteger(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title_uk", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("releases", JSONB(), nullable=False),
        sa.Column("etag", sa.Text(), nullable=True),
        _timestamp("collected_at"),
    )
    op.create_table(
        "mikai_stats",
        _title_key(),
        sa.Column("snapshot_date", sa.Date(), primary_key=True, nullable=False),
        sa.Column("anchor", sa.String(64), nullable=True),
        sa.Column("mikai_id", sa.BigInteger(), nullable=False),
        sa.Column("views", sa.BigInteger(), nullable=True),
        sa.Column("list_users", sa.Integer(), nullable=True),
        sa.Column("lists", JSONB(), nullable=False),
        sa.Column("mikai_score", sa.Numeric(4, 2), nullable=True),
        sa.Column("mikai_votes", sa.Integer(), nullable=True),
        sa.Column("hikka_score", sa.Numeric(4, 2), nullable=True),
        sa.Column("hikka_votes", sa.Integer(), nullable=True),
        _timestamp("collected_at"),
    )
    op.create_table(
        "title_localization_overrides",
        _title_key(),
        sa.Column("title_uk", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        _timestamp("updated_at"),
    )
    op.create_table(
        "source_client_registrations",
        sa.Column("provider", sa.String(32), primary_key=True, nullable=False),
        sa.Column("client_name", sa.String(120), nullable=False),
        _timestamp("registered_at"),
    )


def downgrade() -> None:
    for table in (
        "source_client_registrations",
        "title_localization_overrides",
        "mikai_stats",
        "mikai_records",
    ):
        op.drop_table(table)
    op.execute("DELETE FROM source_collections WHERE collector = 'mikai'")
    op.execute("DELETE FROM source_status WHERE provider = 'mikai'")
