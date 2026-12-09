"""The trash: a deleted document stays, marked as deleted, until its time is up

Revision ID: 0094
Revises: 0093
Create Date: 2026-12-10 00:00:00.000000

`documents.trashed_at`, `trashed_by`, `trash_reason` and `trash_detail` say since when and why a
document lies in the trash (`.knowledge/plans/trash.md`); `document_versions.trashed` marks its
versions alike. The unique indexes on the files hold among the documents in use only: a file in
the trash may come in again. Nothing lies in the trash after the update. The downgrade deletes
nothing: it is refused while the trash holds a document.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0094"
down_revision: str | None = "0093"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # SQLite adds the columns in place.
    op.add_column("documents", sa.Column("trashed_at", types.UtcDateTime(), nullable=True))
    op.add_column("documents", sa.Column("trashed_by", sa.Uuid(), nullable=True))
    op.add_column("documents", sa.Column("trash_reason", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("trash_detail", types.json_type(), nullable=True))
    op.create_index(op.f("ix_documents_trashed_at"), "documents", ["trashed_at"])
    op.add_column(
        "document_versions",
        sa.Column("trashed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.drop_index("ix_documents_sha256", table_name="documents")
    op.create_index(
        "ix_documents_sha256",
        "documents",
        ["sha256"],
        unique=True,
        sqlite_where=sa.text("trashed_at IS NULL"),
        postgresql_where=sa.text("trashed_at IS NULL"),
    )
    op.drop_index("ix_document_versions_sha256", table_name="document_versions")
    op.create_index(
        "ix_document_versions_sha256",
        "document_versions",
        ["sha256"],
        unique=True,
        sqlite_where=sa.text("trashed = 0"),
        postgresql_where=sa.text("NOT trashed"),
    )


def downgrade() -> None:
    trashed = op.get_bind().execute(
        sa.text("SELECT count(*) FROM documents WHERE trashed_at IS NOT NULL")
    )
    if trashed.scalar_one():
        raise RuntimeError(
            "the trash holds documents: restore them or delete them for good before the downgrade"
        )
    op.drop_index("ix_document_versions_sha256", table_name="document_versions")
    op.create_index("ix_document_versions_sha256", "document_versions", ["sha256"], unique=True)
    op.drop_index("ix_documents_sha256", table_name="documents")
    op.create_index("ix_documents_sha256", "documents", ["sha256"], unique=True)
    # Dropped in place, not as a batch operation.
    op.drop_column("document_versions", "trashed")
    op.drop_index(op.f("ix_documents_trashed_at"), table_name="documents")
    op.drop_column("documents", "trash_detail")
    op.drop_column("documents", "trash_reason")
    op.drop_column("documents", "trashed_by")
    op.drop_column("documents", "trashed_at")
