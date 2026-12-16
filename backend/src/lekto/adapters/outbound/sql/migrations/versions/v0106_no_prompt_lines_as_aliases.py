"""No alias of a contact is its line of the classification prompt

Revision ID: 0106
Revises: 0105
Create Date: 2026-12-16 00:00:00.000000

The classification prompt lists a contact with aliases as `Name (also written as: Alias; …)`.
Every alias that begins as that line does, with the name of its own contact followed by
` (also written as: `, goes, lines nested in one another included. The beginning is compared
exactly, case included, on SQLite as on Postgres; `%` and `_` stand for themselves. A contact
that loses an alias gets a new version; the aliases it keeps keep their positions.

Nothing else changes: an alias with the marker after another contact's name stays, and so do
contacts and document types, whatever their names hold.

The downgrade changes nothing: the aliases are gone.

Why: `.knowledge/architecture/lekto-reasons-sql-migrations.md`.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0106"
down_revision: str | None = "0105"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MARKER = " (also written as: "
"""What follows a contact's name in its line of the prompt when it has aliases."""


def upgrade() -> None:
    contacts = sa.table(
        "contacts",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.Text()),
        sa.column("version", sa.Integer()),
    )
    aliases = sa.table(
        "contact_aliases", sa.column("contact_id", sa.Uuid()), sa.column("name", sa.Text())
    )
    line = contacts.c.name + MARKER
    # The alias's beginning as long as the contact's name and the marker, compared exactly.
    copied = sa.exists().where(
        aliases.c.contact_id == contacts.c.id,
        sa.func.substr(aliases.c.name, 1, sa.func.length(line)) == line,
    )
    op.execute(contacts.update().where(copied).values(version=contacts.c.version + 1))
    op.execute(aliases.delete().where(copied))


def downgrade() -> None:
    pass
