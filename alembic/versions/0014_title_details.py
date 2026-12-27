"""Store descriptive AniList metadata separately from snapshots.

Revision ID: 0014_title_details
Revises: 0013_episode_airings
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0014_title_details"
down_revision: str | None = "0013_episode_airings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "title_details",
        sa.Column(
            "title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("anilist_id", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("average_score", sa.Integer(), nullable=True),
        sa.Column("genres", JSONB(), nullable=False),
        sa.Column("studios", JSONB(), nullable=False),
        sa.Column("relations", JSONB(), nullable=False),
        sa.Column("format", sa.String(16), nullable=True),
        sa.Column("season", sa.String(16), nullable=True),
        sa.Column("season_year", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(16), nullable=True),
        sa.Column("episodes", sa.Integer(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_refresh_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_title_details_next_refresh_at", "title_details", ["next_refresh_at"])


def downgrade() -> None:
    op.drop_index("ix_title_details_next_refresh_at", table_name="title_details")
    op.drop_table("title_details")
    op.execute("DELETE FROM service_status WHERE name = 'anilist_details'")
