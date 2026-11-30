"""When a document tag was closed

Revision ID: 0088
Revises: 0087
Create Date: 2026-11-30 18:00:00.000000

A document tag of a season or a project that is over can be closed (Tobi, 30.11.2026;
`.knowledge/decisions/2026-11-30-closed-tags.md`): it stays, the classification no longer
proposes it, and the UI hides it but in the document view and the master data. Every tag is
open after the upgrade; the downgrade drops when tags were closed.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0088"
down_revision: str | None = "0087"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("tags") as batch:
        batch.add_column(sa.Column("closed_at", types.UtcDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("tags") as batch:
        batch.drop_column("closed_at")
