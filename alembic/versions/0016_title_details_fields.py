"""Track which title-detail fields were collected and defer failed backfills.

Revision ID: 0016_title_details_fields
Revises: 0015_anilist_studio_mappings
Create Date: 2026-12-27
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0016_title_details_fields"
down_revision: str | None = "0015_anilist_studio_mappings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Fields stored by the collector when this migration was introduced.
FIELDS_WITH_OTHER_STUDIOS = [
    "description",
    "average_score",
    "genres",
    "studios",
    "relations",
    "format",
    "season",
    "season_year",
    "status",
    "episodes",
    "other_studios",
]


def upgrade() -> None:
    op.add_column(
        "title_details",
        sa.Column(
            "collected_fields",
            JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "title_details",
        sa.Column("backfill_retry_at", sa.DateTime(timezone=True), nullable=True),
    )
    # A non-empty list proves that the collector already stored other studios.
    # Empty lists are ambiguous because the previous migration defaulted to [].
    fields = json.dumps(FIELDS_WITH_OTHER_STUDIOS)
    op.execute(
        sa.text(
            "UPDATE title_details SET collected_fields = CAST(:fields AS jsonb) "
            "WHERE collected_at IS NOT NULL AND other_studios <> '[]'::jsonb"
        ).bindparams(fields=fields)
    )


def downgrade() -> None:
    op.drop_column("title_details", "backfill_retry_at")
    op.drop_column("title_details", "collected_fields")
