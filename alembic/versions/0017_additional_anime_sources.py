"""Store cross-provider identifiers and supplemental anime data.

Revision ID: 0017_additional_anime_sources
Revises: 0016_title_details_fields
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0017_additional_anime_sources"
down_revision: str | None = "0016_title_details_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "title_external_ids",
        sa.Column(
            "title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("mapping_source", sa.String(32), primary_key=True, nullable=False),
        sa.Column("provider", sa.String(32), primary_key=True, nullable=False),
        sa.Column("anchor", sa.String(64), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("external_id", sa.String(128), nullable=True),
        sa.Column("candidates", JSONB(), nullable=False),
        sa.Column("extra", JSONB(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "title_source_records",
        sa.Column(
            "title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("source", sa.String(32), primary_key=True, nullable=False),
        sa.Column("anchor", sa.String(64), nullable=True),
        sa.Column("external_id", sa.String(128), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("fields", JSONB(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "source_episodes",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "title_id", sa.Integer(), sa.ForeignKey("titles.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("anchor", sa.String(64), nullable=True),
        sa.Column("mapping_id", sa.String(128), nullable=False),
        sa.Column("external_id", sa.String(255), nullable=False),
        sa.Column("episode", sa.Integer(), nullable=False),
        sa.Column("airing_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("channel", sa.String(300), nullable=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("title_id", "source", "external_id"),
    )
    op.create_index("ix_source_episodes_airing_at", "source_episodes", ["airing_at"])
    op.create_index("ix_source_episodes_title_id", "source_episodes", ["title_id"])
    op.create_table(
        "source_popularity",
        sa.Column(
            "title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("source", sa.String(32), primary_key=True, nullable=False),
        sa.Column("snapshot_date", sa.Date(), primary_key=True, nullable=False),
        sa.Column("anchor", sa.String(64), nullable=True),
        sa.Column("external_id", sa.String(128), nullable=False),
        sa.Column("value", sa.Numeric(18, 4), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "source_posters",
        sa.Column(
            "title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("anchor", sa.String(64), nullable=True),
        sa.Column("external_id", sa.String(128), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "source_collections",
        sa.Column(
            "title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("collector", sa.String(32), primary_key=True, nullable=False),
        sa.Column("mapping_key", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("next_refresh_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "source_status",
        sa.Column("provider", sa.String(32), primary_key=True, nullable=False),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(120), nullable=True),
    )
    # Preserve the existing local title IDs and record their current AniList identifiers.
    op.execute(
        """
        INSERT INTO title_external_ids
            (title_id, mapping_source, provider, anchor, status, external_id,
             candidates, extra, collected_at)
        SELECT id, 'local', 'anilist', external_id, 'resolved',
               CAST(CAST(external_id AS BIGINT) AS VARCHAR),
               jsonb_build_array(CAST(CAST(external_id AS BIGINT) AS VARCHAR)),
               '{}'::jsonb, NOW()
        FROM titles
        WHERE kind = 'anime'
          AND CASE
                WHEN external_id ~ '^[0-9]{1,10}$'
                THEN CAST(external_id AS BIGINT) BETWEEN 1 AND 2147483647
                ELSE FALSE
              END
        """
    )


def downgrade() -> None:
    op.execute(
        "UPDATE titles SET poster_path = NULL "
        "WHERE poster_path LIKE '/posters/tmdb-%' OR poster_path LIKE '/posters/tvmaze-%'"
    )
    op.drop_table("source_status")
    op.drop_table("source_collections")
    op.drop_table("source_posters")
    op.drop_table("source_popularity")
    op.drop_table("source_episodes")
    op.drop_table("title_source_records")
    op.drop_table("title_external_ids")
