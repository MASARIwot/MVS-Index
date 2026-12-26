"""Store MelodicVoice stories separately from collected headlines.

Revision ID: 0012_melodic_voice_stories
Revises: 0011_title_poster_path
Create Date: 2026-12-26
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012_melodic_voice_stories"
down_revision: Union[str, None] = "0011_title_poster_path"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "melodic_voice_stories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'published')",
            name="melodic_voice_stories_status",
        ),
        sa.CheckConstraint(
            "status <> 'published' OR published_at IS NOT NULL",
            name="melodic_voice_stories_published_at",
        ),
    )
    op.create_index(
        "melodic_voice_stories_published_at_idx",
        "melodic_voice_stories",
        ["published_at"],
    )


def downgrade() -> None:
    op.drop_index("melodic_voice_stories_published_at_idx", table_name="melodic_voice_stories")
    op.drop_table("melodic_voice_stories")
