"""The reasons of a log entry with their codes

Revision ID: 0038
Revises: 0037
Create Date: 2026-10-23 21:00:00.000000

A processing log entry keeps its reasons with their codes (`processing_log.reasons`)
beside the English text (`reason`). Entries written before have none: their text stays as it
is, read as written (no translating back).

SQLite adds the column in place. The downgrade drops it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("processing_log", sa.Column("reasons", types.json_type(), nullable=True))


def downgrade() -> None:
    # Dropped in place, not as a batch operation.
    op.drop_column("processing_log", "reasons")
