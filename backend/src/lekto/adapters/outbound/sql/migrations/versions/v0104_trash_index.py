"""The index of the trash covers only the documents in the trash

Revision ID: 0104
Revises: 0103
Create Date: 2026-12-14 00:00:01.000000

`ix_documents_trashed_at` listed every document, nearly all of them with NULL. SQLite, which
keeps no statistics here, took it for any search among the documents in use (`trashed_at IS
NULL`) and read them all, instead of the index of the date or the day a document was added.
As a partial index it serves the trash alone, on PostgreSQL too.

The downgrade puts the index over all documents back.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0104"
down_revision: str | None = "0103"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index(op.f("ix_documents_trashed_at"), table_name="documents")
    op.create_index(
        "ix_documents_trashed_at",
        "documents",
        ["trashed_at"],
        sqlite_where=sa.text("trashed_at IS NOT NULL"),
        postgresql_where=sa.text("trashed_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_documents_trashed_at", table_name="documents")
    op.create_index(op.f("ix_documents_trashed_at"), "documents", ["trashed_at"])
