"""Add versioned time series aggregates

Revision ID: 0023_ts_aggregates
Revises: 0022_wikipedia_series
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0023_ts_aggregates"
down_revision: Union[str, None] = "0022_wikipedia_series"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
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


def downgrade() -> None:
    op.execute("DELETE FROM ts_runs WHERE kind = 'aggregate'")
    op.drop_table("ts_aggregates")
