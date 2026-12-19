"""Names proposed for master data by who may not create them

Revision ID: 0108
Revises: 0107
Create Date: 2026-12-19 00:00:00.000000

`proposals`: a name proposed as a contact, a document type or a document tag, one per kind and
name regardless of case, open, rejected (with a note) or done; `proposal_documents`: the
documents it was proposed for, by whom and when. None is made. The kind of notification
`proposals` (a name was proposed that the person may create) is on for everyone who saved
preferences with a kind on, as it is by default; whoever switched every kind off keeps none.

The downgrade drops both tables and the kind `proposals`.
"""

from collections.abc import Callable, Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0108"
down_revision: str | None = "0107"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PROPOSALS_KIND = "proposals"
_preferences = sa.table(
    "push_preferences", sa.column("user_id", sa.Uuid()), sa.column("kinds", types.json_type())
)


def _kinds(change: Callable[[list[str]], list[str]]) -> None:
    """Change the kinds every person's preferences hold."""
    connection = op.get_bind()
    rows = connection.execute(sa.select(_preferences.c.user_id, _preferences.c.kinds)).all()
    for user, kinds in rows:
        changed = change(list(kinds or []))
        if changed != list(kinds or []):
            connection.execute(
                _preferences.update().where(_preferences.c.user_id == user).values(kinds=changed)
            )


def upgrade() -> None:
    op.create_table(
        "proposals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("name_key", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", types.UtcDateTime(), nullable=False),
        sa.Column("decided_at", types.UtcDateTime(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("made_id", sa.Uuid(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["decided_by"], ["users.id"], name=op.f("fk_proposals_decided_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proposals")),
        sa.UniqueConstraint("kind", "name_key", name=op.f("uq_proposals_kind_name_key")),
    )
    op.create_index(op.f("ix_proposals_status"), "proposals", ["status"], unique=False)
    op.create_table(
        "proposal_documents",
        sa.Column("proposal_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("at", types.UtcDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["proposal_id"],
            ["proposals.id"],
            name=op.f("fk_proposal_documents_proposal_id_proposals"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_proposal_documents_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_proposal_documents_user_id_users")
        ),
        sa.PrimaryKeyConstraint("proposal_id", "document_id", name=op.f("pk_proposal_documents")),
    )
    op.create_index(
        op.f("ix_proposal_documents_document_id"),
        "proposal_documents",
        ["document_id"],
        unique=False,
    )
    _kinds(lambda kinds: sorted({*kinds, _PROPOSALS_KIND}) if kinds else kinds)


def downgrade() -> None:
    _kinds(lambda kinds: [kind for kind in kinds if kind != _PROPOSALS_KIND])
    op.drop_index(op.f("ix_proposal_documents_document_id"), table_name="proposal_documents")
    op.drop_table("proposal_documents")
    op.drop_index(op.f("ix_proposals_status"), table_name="proposals")
    op.drop_table("proposals")
