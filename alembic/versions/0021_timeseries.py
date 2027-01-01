"""Add shared time series

Revision ID: 0021_timeseries
Revises: 0020_mikai_source
Create Date: 2027-01-01 23:44:58.993968

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0021_timeseries"
down_revision: Union[str, None] = "0020_mikai_source"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ts_sources",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("terms_url", sa.Text(), nullable=True),
        sa.Column("attribution", sa.Text(), nullable=True),
        sa.Column("retention_days", sa.Integer(), nullable=True),
        sa.Column("allow_derived", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("public_access", sa.String(length=16), server_default="none", nullable=False),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_table(
        "ts_entities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("external_key", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("state", sa.String(length=16), server_default="active", nullable=False),
        sa.ForeignKeyConstraint(
            ["source"],
            ["ts_sources.code"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "external_key"),
    )
    op.create_table(
        "ts_metrics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("version", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("origin", sa.String(length=32), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("grain_days", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("rounding", sa.Double(), nullable=True),
        sa.Column("revision_policy", sa.String(length=8), server_default="latest", nullable=False),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source"],
            ["ts_sources.code"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", "version"),
    )
    op.create_table(
        "ts_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("target_day", sa.Date(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expected", sa.Integer(), server_default="0", nullable=False),
        sa.Column("received", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "missing", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["source"],
            ["ts_sources.code"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "kind", "target_day"),
    )
    op.create_table(
        "ts_entity_links",
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("title_id", sa.Integer(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("method", sa.String(length=32), nullable=False),
        sa.Column("franchise_key", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["entity_id"], ["ts_entities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["title_id"], ["titles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entity_id", "title_id", "valid_from"),
    )
    op.create_index(
        op.f("ix_ts_entity_links_title_id"), "ts_entity_links", ["title_id"], unique=False
    )
    op.create_table(
        "ts_series",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("metric_id", sa.Integer(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("geo", sa.String(length=48), nullable=False),
        sa.Column("geo_basis", sa.String(length=16), nullable=False),
        sa.ForeignKeyConstraint(["entity_id"], ["ts_entities.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["metric_id"],
            ["ts_metrics.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("metric_id", "entity_id", "geo"),
    )
    op.create_table(
        "ts_observation_revisions",
        sa.Column("series_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("revision", sa.SmallInteger(), nullable=False),
        sa.Column("value", sa.Double(), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["series_id"], ["ts_series.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("series_id", "day", "revision"),
    )
    op.create_table(
        "ts_observations",
        sa.Column("series_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("value", sa.Double(), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("flags", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("revision", sa.SmallInteger(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(["series_id"], ["ts_series.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("series_id", "day"),
    )
    op.create_index("ix_ts_observations_day", "ts_observations", ["day", "series_id"], unique=False)
    op.add_column("anime_news_items", sa.Column("first_seen_at", sa.DateTime(timezone=True)))
    # Set the default afterwards so existing rows stay unknown.
    op.alter_column("anime_news_items", "first_seen_at", server_default=sa.text("now()"))
    op.add_column("mention_snapshots", sa.Column("collected_at", sa.DateTime(timezone=True)))
    op.execute(
        "INSERT INTO ts_sources (code, name, terms_url, attribution, allow_derived, public_access)"
        " VALUES ('mikai', 'Mikai', 'https://api.mikai.me/public/docs#terms',"
        " 'Дані: mikai.me', true, 'full')"
    )
    op.execute(
        """INSERT INTO ts_metrics (source, code, origin, unit, kind, rounding, definition) VALUES
('mikai','mikai.views','mikai','views','counter',10,'Mikai title views; definition unpublished, rounded to 10'),
('mikai','mikai.list_users','mikai','users','counter',NULL,'Users with the title on a Mikai list'),
('mikai','mikai.score','mikai','score_10','average',NULL,'Average Mikai score; sample_size is votes'),
('mikai','mikai.hikka_score','hikka','score_10','average',NULL,'Average Hikka score via Mikai; sample_size is votes'),
('mikai','mikai.list.planned','mikai','users','gauge',NULL,'Mikai users with status planned'),
('mikai','mikai.list.watching','mikai','users','gauge',NULL,'Mikai users with status watching'),
('mikai','mikai.list.completed','mikai','users','gauge',NULL,'Mikai users with status completed'),
('mikai','mikai.list.paused','mikai','users','gauge',NULL,'Mikai users with status paused'),
('mikai','mikai.list.dropped','mikai','users','gauge',NULL,'Mikai users with status dropped')"""
    )
    # Move existing Mikai schedules to the fixed UTC-day slot.
    op.execute(
        """UPDATE source_collections SET next_refresh_at =
        (date_trunc('day', next_refresh_at AT TIME ZONE 'UTC') + interval '1 hour') AT TIME ZONE 'UTC'
        WHERE collector = 'mikai' AND status IN ('stored', 'missing')"""
    )


def downgrade() -> None:
    op.drop_column("mention_snapshots", "collected_at")
    op.drop_column("anime_news_items", "first_seen_at")
    op.drop_index("ix_ts_observations_day", table_name="ts_observations")
    op.drop_table("ts_observations")
    op.drop_table("ts_observation_revisions")
    op.drop_table("ts_series")
    op.drop_index(op.f("ix_ts_entity_links_title_id"), table_name="ts_entity_links")
    op.drop_table("ts_entity_links")
    op.drop_table("ts_runs")
    op.drop_table("ts_metrics")
    op.drop_table("ts_entities")
    op.drop_table("ts_sources")
