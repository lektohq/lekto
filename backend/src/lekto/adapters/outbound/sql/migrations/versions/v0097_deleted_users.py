"""Deleted users stay: `users.deleted_at`

Revision ID: 0097
Revises: 0096
Create Date: 2026-12-11 00:00:00.000000

Deleting a user keeps them, inactive, with their names, where history names them
(`.knowledge/plans/soft-delete-users.md`); `users.deleted_at` says since when. No user is deleted
after the update: those deleted before are gone. The downgrade keeps a deleted user as a
deactivated one.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0097"
down_revision: str | None = "0096"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # SQLite adds the column in place.
    op.add_column("users", sa.Column("deleted_at", types.UtcDateTime(), nullable=True))


def downgrade() -> None:
    # Dropped in place, not as a batch operation.
    op.drop_column("users", "deleted_at")
