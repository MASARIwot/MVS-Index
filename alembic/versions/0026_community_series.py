"""Add Annict and aniSearch series and a persisted fetch schedule

Revision ID: 0026_community_series
Revises: 0025_compact_aggregates
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0026_community_series"
down_revision: Union[str, None] = "0025_compact_aggregates"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SOURCES = "('annict', 'anisearch')"


def upgrade() -> None:
    op.create_table(
        "source_fetch_schedules",
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("endpoint", sa.String(32), nullable=False),
        sa.Column("next_allowed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("disabled_reason", sa.String(64)),
        sa.Column("credential", sa.String(16)),
        sa.ForeignKeyConstraint(["source"], ["ts_sources.code"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("source", "endpoint"),
    )
    op.execute(
        """INSERT INTO ts_sources (code, name, terms_url, attribution, allow_derived, public_access) VALUES
('annict','Annict','https://annict.com/en/terms/api','Дані: Annict',false,'none'),
('anisearch','aniSearch','https://api.anisearch.com/docs/api_database.html','Дані: aniSearch',false,'none')"""
    )
    op.execute(
        """INSERT INTO ts_metrics (source, code, origin, unit, kind, definition) VALUES
('annict','annict.watchers','annict','users','counter','Users with any status for the work on Annict, including planned'),
('annict','annict.reviews','annict','reviews','counter','Reviews of the work on Annict'),
('anisearch','anisearch.members','anisearch','users','counter','aniSearch members with the title'),
('anisearch','anisearch.ratings','anisearch','votes','counter','Number of aniSearch ratings'),
('anisearch','anisearch.score','anisearch','score_100','average','aniSearch score on a 0-100 scale; sample_size is ratings'),
('anisearch','anisearch.rank','anisearch','rank','rank','aniSearch rank')"""
    )


def downgrade() -> None:
    op.drop_table("source_fetch_schedules")
    op.execute(f"DELETE FROM title_external_ids WHERE mapping_source IN {SOURCES}")
    op.execute(f"DELETE FROM ts_entities WHERE source IN {SOURCES}")
    op.execute(f"DELETE FROM ts_runs WHERE source IN {SOURCES}")
    op.execute(f"DELETE FROM ts_metrics WHERE source IN {SOURCES}")
    op.execute(f"DELETE FROM ts_sources WHERE code IN {SOURCES}")
