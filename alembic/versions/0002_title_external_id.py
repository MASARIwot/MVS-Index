"""Unique AniList and Steam ids on titles.

Revision ID: 0002_title_external_id
Revises: 0001_initial
Create Date: 2026-12-23
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0002_title_external_id"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint("titles_kind_external_id_key", "titles", ["kind", "external_id"])


def downgrade() -> None:
    op.drop_constraint("titles_kind_external_id_key", "titles", type_="unique")
