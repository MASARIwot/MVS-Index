"""Keep the stored poster link with each title.

Revision ID: 0011_title_poster_path
Revises: 0010_calendar_source
Create Date: 2026-12-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011_title_poster_path"
down_revision: Union[str, None] = "0010_calendar_source"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("titles", sa.Column("poster_path", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("titles", "poster_path")
