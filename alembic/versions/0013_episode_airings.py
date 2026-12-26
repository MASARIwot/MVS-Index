"""Store upcoming AniList episode airings separately from calendar dates.

Revision ID: 0013_episode_airings
Revises: 0012_melodic_voice_stories
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_episode_airings"
down_revision: str | None = "0012_melodic_voice_stories"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "episode_airings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("anilist_id", sa.Integer(), nullable=False, unique=True),
        sa.Column("media_id", sa.Integer(), nullable=False),
        sa.Column(
            "title_id",
            sa.Integer(),
            sa.ForeignKey("titles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("label_en", sa.String(length=300), nullable=False),
        sa.Column("label_uk", sa.String(length=300), nullable=False),
        sa.Column("episode", sa.Integer(), nullable=False),
        sa.Column("airing_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("episode >= 0", name="episode_airings_episode_nonnegative"),
    )
    op.create_index("ix_episode_airings_airing_at", "episode_airings", ["airing_at"])


def downgrade() -> None:
    op.drop_index("ix_episode_airings_airing_at", table_name="episode_airings")
    op.drop_table("episode_airings")
    op.execute(
        "DELETE FROM service_status WHERE name IN ('episode_airings', 'episode_airings_success')"
    )
