"""No alias of a contact is its line of the classification prompt

Revision ID: 0106
Revises: 0105
Create Date: 2026-12-16 00:00:00.000000

The classification prompt lists a contact with aliases as `Name (also written as: Alias; …)`,
its name on one line. Every alias that begins as that line does, with the name of its own
contact as the prompt writes it followed by ` (also written as: `, goes, lines nested in one
another included. The beginning is compared exactly, case included. A contact that loses an
alias gets a new version; the aliases it keeps keep their positions.

Nothing else changes: an alias with the marker after another contact's name stays, and so do
contacts and document types, whatever their names hold.

The downgrade changes nothing: the aliases are gone.

Why: `.knowledge/architecture/lekto-reasons-sql-migrations.md`.
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0106"
down_revision: str | None = "0105"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MARKER = " (also written as: "
"""What follows a contact's name in its line of the prompt when it has aliases."""
_LINE_BREAKING = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


def _one_line(text: str) -> str:
    """Line-breaking characters and runs of white space as one space: a name as the prompt
    writes it."""
    return " ".join(_LINE_BREAKING.sub(" ", text).split())


def upgrade() -> None:
    bind = op.get_bind()
    contacts = sa.table(
        "contacts",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.Text()),
        sa.column("version", sa.Integer()),
    )
    aliases = sa.table(
        "contact_aliases",
        sa.column("contact_id", sa.Uuid()),
        sa.column("name", sa.Text()),
        sa.column("name_key", sa.Text()),
    )
    lines = {
        id: _one_line(name) + MARKER
        for id, name in bind.execute(sa.select(contacts.c.id, contacts.c.name))
    }
    copied = [
        (contact, key)
        for contact, name, key in bind.execute(
            sa.select(aliases.c.contact_id, aliases.c.name, aliases.c.name_key)
        )
        if name.startswith(lines[contact])
    ]
    for _, key in copied:
        bind.execute(aliases.delete().where(aliases.c.name_key == key))
    for contact in {contact for contact, _ in copied}:
        bind.execute(
            contacts.update().where(contacts.c.id == contact).values(version=contacts.c.version + 1)
        )


def downgrade() -> None:
    pass
