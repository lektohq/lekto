"""Deleted users stay: `users.deleted_at`

Revision ID: 0097
Revises: 0096
Create Date: 2026-12-11 00:00:00.000000

Deleting a user keeps them, inactive, with their names, where history names them
(`.knowledge/plans/soft-delete-users.md`); `users.deleted_at` says since when. No user is deleted
after the update: those deleted before are gone. The downgrade keeps a deleted user as a
deactivated one and gives them an empty personal space, as every user has one before.
"""

import os
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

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


_PERSONAL = "Personal"  # as `domain.spaces.PERSONAL_SPACE_NAME`

_users = sa.table("users", sa.column("id", sa.Uuid()), sa.column("deleted_at"))
_spaces = sa.table(
    "spaces",
    sa.column("id", sa.Uuid()),
    sa.column("name", sa.Text()),
    sa.column("name_key", sa.Text()),
    sa.column("personal_of", sa.Uuid()),
    sa.column("created_at", types.UtcDateTime()),
    sa.column("version", sa.Integer()),
)
_members = sa.table(
    "space_members",
    sa.column("space_id", sa.Uuid()),
    sa.column("user_id", sa.Uuid()),
    sa.column("role", sa.Text()),
)


def downgrade() -> None:
    connection = op.get_bind()
    owners = sa.select(_spaces.c.personal_of).where(_spaces.c.personal_of.is_not(None))
    deleted = connection.execute(
        sa.select(_users.c.id).where(_users.c.deleted_at.is_not(None), _users.c.id.not_in(owners))
    )
    now = datetime.now(UTC)
    for user in [row.id for row in deleted]:
        space = _new_id()
        connection.execute(
            sa.insert(_spaces).values(
                id=space,
                name=_PERSONAL,
                name_key=_PERSONAL.casefold(),
                personal_of=user,
                created_at=now,
                version=1,
            )
        )
        connection.execute(sa.insert(_members).values(space_id=space, user_id=user, role="edit"))
    # Dropped in place, not as a batch operation.
    op.drop_column("users", "deleted_at")


def _new_id() -> uuid.UUID:
    """A UUIDv7, as `lekto.core.domain.ids.new_id` makes it today (a revision keeps its own
    copy)."""
    milliseconds = time.time_ns() // 1_000_000 & ((1 << 48) - 1)
    random = int.from_bytes(os.urandom(10))
    value = milliseconds << 80 | random
    value = value & ~(0xF << 76) | 0x7 << 76  # version 7
    value = value & ~(0x3 << 62) | 0x2 << 62  # variant RFC 9562
    return uuid.UUID(int=value)
