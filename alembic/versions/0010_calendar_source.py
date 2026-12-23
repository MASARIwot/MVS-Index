"""Keep the public source key with each collected calendar event.

Revision ID: 0010_calendar_source
Revises: 0009_anime_news_image
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_calendar_source"
down_revision: Union[str, None] = "0009_anime_news_image"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("calendar_events", sa.Column("source", sa.String(length=32), nullable=True))
    op.add_column("calendar_events", sa.Column("external_id", sa.String(length=64), nullable=True))
    op.create_unique_constraint(
        "calendar_events_source_external_id_key",
        "calendar_events",
        ["source", "external_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "calendar_events_source_external_id_key",
        "calendar_events",
        type_="unique",
    )
    op.drop_column("calendar_events", "external_id")
    op.drop_column("calendar_events", "source")
