"""Record how each Wikipedia mapping was found

Revision ID: 0024_wiki_mapping_method
Revises: 0023_ts_aggregates
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0024_wiki_mapping_method"
down_revision: Union[str, None] = "0023_ts_aggregates"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # NULL marks rows from before the fallback chain, which triggers a remap.
    op.add_column("wiki_mappings", sa.Column("method", sa.String(32)))


def downgrade() -> None:
    op.drop_column("wiki_mappings", "method")
