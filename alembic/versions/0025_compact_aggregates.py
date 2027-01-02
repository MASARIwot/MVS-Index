"""Compact recomputable aggregates and reclaim their space

Revision ID: 0025_compact_aggregates
Revises: 0024_wiki_mapping_method
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0025_compact_aggregates"
down_revision: Union[str, None] = "0024_wiki_mapping_method"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

KEY = ("series_id", "day", "window_days", "subject_key", "method_version")


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '30s'")
    # Keep base results so the API keeps answering; comparisons are computed on read.
    op.execute(
        """CREATE TEMP TABLE kept_aggregates ON COMMIT DROP AS
        WITH subjects AS (
            SELECT DISTINCT ON (s.metric_id, s.geo, k.scope, k.subject_key)
                s.id AS series_id, s.metric_id, s.geo, k.scope, k.subject_key
            FROM ts_series s
            JOIN ts_entities e ON e.id = s.entity_id
            JOIN ts_entity_links l ON l.entity_id = e.id
            CROSS JOIN LATERAL (SELECT
                CASE WHEN l.franchise_key IS NULL THEN 'title' ELSE 'franchise' END AS scope,
                COALESCE(l.franchise_key, l.title_id::text) AS subject_key) k
            WHERE l.valid_to IS NULL AND e.state <> 'gone'
            ORDER BY s.metric_id, s.geo, k.scope, k.subject_key, s.id
        )
        SELECT a.value, k.series_id, a.day, a.share, a.percentile, a.method_version,
               a.window_days, a.actual_days, a.flags, a.subject_key
        FROM ts_aggregates a JOIN subjects k USING (metric_id, geo, scope, subject_key)
        WHERE a.day >= (now() AT TIME ZONE 'utc')::date - 90 OR extract(isodow FROM a.day) = 7"""
    )
    # Dropping the table returns its disk space at once.
    op.drop_table("ts_aggregates")
    op.create_table(
        "ts_aggregates",
        sa.Column("value", sa.Double(), nullable=False),
        sa.Column("series_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("share", sa.REAL()),
        sa.Column("percentile", sa.REAL()),
        sa.Column("method_version", sa.SmallInteger(), nullable=False),
        sa.Column("window_days", sa.SmallInteger(), nullable=False),
        sa.Column("actual_days", sa.SmallInteger(), nullable=False),
        sa.Column("flags", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("subject_key", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(["series_id"], ["ts_series.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint(*KEY),
    )
    op.execute(f"INSERT INTO ts_aggregates SELECT * FROM kept_aggregates ORDER BY {', '.join(KEY)}")
    op.execute("DROP TABLE kept_aggregates")


def downgrade() -> None:
    op.execute("DELETE FROM ts_runs WHERE kind = 'aggregate'")
    op.drop_table("ts_aggregates")
    op.create_table(
        "ts_aggregates",
        sa.Column("method_version", sa.SmallInteger(), nullable=False),
        sa.Column("scope", sa.String(32), nullable=False),
        sa.Column("metric_id", sa.Integer(), nullable=False),
        sa.Column("geo", sa.String(48), nullable=False),
        sa.Column("window_days", sa.SmallInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("subject_key", sa.String(64), nullable=False),
        sa.Column("value", sa.Double(), nullable=False),
        sa.Column("share", sa.Double()),
        sa.Column("percentile", sa.Double()),
        sa.Column("coverage", sa.Double(), nullable=False),
        sa.Column("actual_days", sa.SmallInteger(), nullable=False),
        sa.Column("flags", sa.SmallInteger(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(["metric_id"], ["ts_metrics.id"]),
        sa.PrimaryKeyConstraint(
            "method_version", "scope", "metric_id", "geo", "window_days", "day", "subject_key"
        ),
    )
    op.create_index("ix_ts_aggregates_metric_day", "ts_aggregates", ["metric_id", "day"])
