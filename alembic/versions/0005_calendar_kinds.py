"""Constrain stored calendar event kinds.

Revision ID: 0005_calendar_kinds
Revises: 0004_facts_trends_demo
Create Date: 2026-12-23
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0005_calendar_kinds"
down_revision: Union[str, None] = "0004_facts_trends_demo"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

KIND_CHECK = (
    "kind IN ('premiere', 'season_finale', 'studio_announcement', 'game_release')"
)


def upgrade() -> None:
    op.create_check_constraint("calendar_events_kind", "calendar_events", KIND_CHECK)
    op.create_index("calendar_events_event_date_idx", "calendar_events", ["event_date"])


def downgrade() -> None:
    op.drop_index("calendar_events_event_date_idx", table_name="calendar_events")
    op.drop_constraint("calendar_events_kind", "calendar_events", type_="check")
