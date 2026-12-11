"""Why a mailbox's or folder's fallback became nothing

Revision ID: 0097
Revises: 0096
Create Date: 2026-12-11 12:00:00.000000

`mailboxes.fallback_reason` and `intake_folders.fallback_reason` (JSON, a reason): deleting or
deactivating the person a fallback takes everything for sets the fallback to nothing and keeps
why, until an admin chooses the fallback anew. Empty for every row now.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0097"
down_revision: str | None = "0096"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("mailboxes", "intake_folders")


def upgrade() -> None:
    # SQLite adds the column in place.
    for table in TABLES:
        op.add_column(table, sa.Column("fallback_reason", types.json_type(), nullable=True))


def downgrade() -> None:
    # Dropped in place, not as a batch operation.
    for table in TABLES:
        op.drop_column(table, "fallback_reason")
