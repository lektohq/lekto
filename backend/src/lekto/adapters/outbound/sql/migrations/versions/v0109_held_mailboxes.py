"""Whether a mailbox reads no further until a mail rule takes mails

Revision ID: 0109
Revises: 0108
Create Date: 2026-12-25 00:00:00.000000

`mailboxes.held`: false for every mailbox; its next fetch says.

SQLite adds the column in place. The downgrade drops it; a mailbox that takes all mails
(`start: all`, which the version before does not know) then takes those from a day on that lies
before any mail.
"""

from collections.abc import Sequence
from datetime import date

import sqlalchemy as sa
from alembic import op

revision: str = "0109"
down_revision: str | None = "0108"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FIRST_DAY = date(1970, 1, 1)
_mailboxes = sa.table("mailboxes", sa.column("start", sa.Text()), sa.column("since", sa.Date()))


def upgrade() -> None:
    op.add_column(
        "mailboxes", sa.Column("held", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    op.execute(
        _mailboxes.update()
        .where(_mailboxes.c.start == "all")
        .values(start="since_date", since=_FIRST_DAY)
    )
    # Dropped in place, not as a batch operation.
    op.drop_column("mailboxes", "held")
