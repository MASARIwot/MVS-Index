"""Add Wikipedia, AniList and Steam series and title state history

Revision ID: 0022_wikipedia_series
Revises: 0021_timeseries
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022_wikipedia_series"
down_revision: Union[str, None] = "0021_timeseries"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SOURCES = "('wikipedia', 'anilist', 'steam')"


def upgrade() -> None:
    op.add_column("ts_metrics", sa.Column("public_access", sa.String(16)))
    op.add_column("ts_metrics", sa.Column("allow_derived", sa.Boolean()))
    op.execute(
        "UPDATE ts_metrics SET public_access = 'none', allow_derived = false"
        " WHERE code = 'mikai.hikka_score'"
    )
    op.execute(
        "UPDATE ts_metrics SET definition = 'Mikai title page opens, at most once per 15 minutes"
        " per device, rounded down to tens' WHERE code = 'mikai.views'"
    )
    op.add_column("ts_entities", sa.Column("state_reason", sa.String(32)))
    op.add_column("ts_entities", sa.Column("next_refresh_at", sa.DateTime(timezone=True)))
    op.add_column("ts_entities", sa.Column("collected_through", sa.Date()))
    op.create_table(
        "wiki_mappings",
        sa.Column("title_id", sa.Integer(), nullable=False),
        sa.Column("wikidata_id", sa.String(32)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("franchise_key", sa.String(64)),
        sa.Column("label", sa.Text()),
        sa.Column("reason", sa.String(32)),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["title_id"], ["titles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("title_id"),
    )
    op.create_table(
        "title_state_history",
        sa.Column("title_id", sa.Integer(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date()),
        sa.Column("status", sa.String(16)),
        sa.Column("format", sa.String(16)),
        sa.Column("tracked", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["title_id"], ["titles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("title_id", "valid_from"),
    )
    op.execute(
        """INSERT INTO ts_sources (code, name, terms_url, attribution, allow_derived, public_access) VALUES
('wikipedia','Wikipedia','https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/access-policy.html','Дані: Wikimedia Analytics API (CC0)',true,'full'),
('anilist','AniList','https://docs.anilist.co/guide/terms-of-use','Дані: AniList',false,'none'),
('steam','Steam','https://steamcommunity.com/dev/apiterms','Дані: Steam',false,'none')"""
    )
    op.execute(
        """INSERT INTO ts_metrics (source, code, origin, unit, kind, revision_policy, definition) VALUES
('wikipedia','wikipedia.pageviews','wikipedia','views','flow','revise','Daily user page views of one Wikipedia article, excluding redirects'),
('anilist','anilist.popularity','anilist','users','counter','latest','Users with the title on an AniList list'),
('anilist','anilist.trending','anilist','points','gauge','latest','AniList trending activity'),
('steam','steam.players','steam','players','gauge','latest','Current Steam players')"""
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM ts_entities WHERE source IN {SOURCES}")
    op.execute(f"DELETE FROM ts_runs WHERE source IN {SOURCES}")
    op.execute(f"DELETE FROM ts_metrics WHERE source IN {SOURCES}")
    op.execute(f"DELETE FROM ts_sources WHERE code IN {SOURCES}")
    op.execute(
        "UPDATE ts_metrics SET definition = 'Mikai title views; definition unpublished,"
        " rounded to 10' WHERE code = 'mikai.views'"
    )
    op.drop_column("ts_metrics", "allow_derived")
    op.drop_column("ts_metrics", "public_access")
    op.drop_table("title_state_history")
    op.drop_table("wiki_mappings")
    for column in ("collected_through", "next_refresh_at", "state_reason"):
        op.drop_column("ts_entities", column)
