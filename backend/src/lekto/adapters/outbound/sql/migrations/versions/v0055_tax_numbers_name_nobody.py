"""A tax number names no user

Revision ID: 0055
Revises: 0054
Create Date: 2026-11-02 12:00:00.000000

A tax number that named a user names nobody: one training had given to the user whose documents
it stood in keeps its row and stays visible to the members of the spaces it was learned in;
one a user entered as theirs is dropped.

The downgrade changes nothing: whom a number named is gone.

Why: `.knowledge/architecture/lekto-reasons-sql-migrations.md`.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    identifiers = sa.table(
        "contact_identifiers", sa.column("kind"), sa.column("source"), sa.column("user_id")
    )
    named = (identifiers.c.kind == "tax_number") & identifiers.c.user_id.is_not(None)
    op.execute(identifiers.delete().where(named & (identifiers.c.source == "manual")))
    op.execute(identifiers.update().where(named).values(user_id=None))


def downgrade() -> None:
    pass
