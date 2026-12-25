"""Whether a mailbox reads no further until a mail rule takes mails

Revision ID: 0109
Revises: 0108
Create Date: 2026-12-25 00:00:00.000000

`mailboxes.held`: false for every mailbox; its next fetch says.

SQLite adds the column in place; the downgrade drops it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0109"
down_revision: str | None = "0108"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mailboxes", sa.Column("held", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    # Dropped in place, not as a batch operation.
    op.drop_column("mailboxes", "held")
