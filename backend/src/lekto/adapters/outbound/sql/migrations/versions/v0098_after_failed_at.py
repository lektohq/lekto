"""When deleting or moving a file of an intake folder first failed

Revision ID: 0098
Revises: 0097
Create Date: 2026-12-11 13:00:00.000000

`folder_records.after_failed_at`: the admins hear of a file Lekto could not delete or move the
first time it fails, not again at each run that tries anew. Empty for every row now: a file that
fails still is told of once more, at the next run.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0098"
down_revision: str | None = "0097"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # SQLite adds the column in place.
    op.add_column(
        "folder_records", sa.Column("after_failed_at", types.UtcDateTime(), nullable=True)
    )


def downgrade() -> None:
    # Dropped in place, not as a batch operation.
    op.drop_column("folder_records", "after_failed_at")
