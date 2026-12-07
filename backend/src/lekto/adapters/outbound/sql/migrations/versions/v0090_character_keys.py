"""Whether the web UI's shortcuts of a single character key act for a user

Revision ID: 0090
Revises: 0089
Create Date: 2026-12-07 10:00:00.000000

`users.character_keys`: the web UI's shortcuts of a single character key (`J`, `/`) act only
while it is true; those with a modifier always do (`.knowledge/plans/keyboard-shortcuts-plan.md`).
Every user has them on after the upgrade; the downgrade drops the column.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0090"
down_revision: str | None = "0089"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("character_keys", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    # Dropped in place, not as a batch operation.
    op.drop_column("users", "character_keys")
