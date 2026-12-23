"""Keep the article image URL with each stored anime headline.

Revision ID: 0009_anime_news_image
Revises: 0008_anime_news
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009_anime_news_image"
down_revision: Union[str, None] = "0008_anime_news"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("anime_news_items", sa.Column("image_url", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("anime_news_items", "image_url")
