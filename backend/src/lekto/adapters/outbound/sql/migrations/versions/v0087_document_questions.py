"""The questions a yellow document leaves open, for the inbox's groups

Revision ID: 0087
Revises: 0086
Create Date: 2026-11-30 12:00:00.000000

The inbox stands in groups by what is to be done (Tobi, 30.11.2026;
`.knowledge/decisions/2026-11-30-inbox-by-question.md`), sorted and paged by the database. An
uncertain node keeps the fields it left open in its state (`open_fields`), and the questions of a
yellow document stand in `document_questions`.

The upgrade fills both for the documents that are yellow now, from the latest log entry of each
uncertain node that processing wrote: its checks that are not OK. The entries written beside
processing (a change by a person, a rule applied on request, a space chosen by hand) stand under
a node too and say nothing about its state (`ProcessingHistory.latest` leaves them out as well).
The mapping of a check to its question is the one of `domain.inbox.question_of` at this
revision. The downgrade drops the table and the open fields.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0087"
down_revision: str | None = "0086"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_QUESTIONS = ("document_date", "contact", "topic", "document_type", "space", "title", "review")
_FIELDS, _OTHER, _FIELD_PREFIX = "fields", "other", "field:"
# `model_version` of the entries written beside processing (`pipeline.OUTSIDE_PIPELINE` at this
# revision).
_BESIDE = ("rules:change", "rules:apply", "person:space")

_documents = sa.table(
    "documents",
    sa.column("id", sa.Uuid()),
    sa.column("lane", sa.Text()),
    sa.column("processing_nodes", types.json_type()),
)
_log = sa.table(
    "processing_log",
    sa.column("seq", sa.BigInteger()),
    sa.column("document_id", sa.Uuid()),
    sa.column("node", sa.Text()),
    sa.column("model_version", sa.Text()),
    sa.column("output", types.json_type()),
)


def upgrade() -> None:
    questions = op.create_table(
        "document_questions",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_questions_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("document_id", "question", name=op.f("pk_document_questions")),
    )
    connection = op.get_bind()
    yellow = connection.execute(
        sa.select(_documents.c.id, _documents.c.processing_nodes).where(
            _documents.c.lane == "yellow"
        )
    ).all()
    for document, stored in yellow:
        nodes = {node: dict(state) for node, state in (stored or {}).items()}
        found: set[str] = set()
        for node, state in nodes.items():
            if state.get("outcome") != "uncertain":
                continue
            open_fields = _open_fields(connection, document, node)
            if open_fields:
                state["open_fields"] = open_fields
            found.update(_question(field) for field in open_fields)
            if not open_fields:
                found.add(_OTHER)
        connection.execute(
            sa.update(_documents).where(_documents.c.id == document).values(processing_nodes=nodes)
        )
        rows = [{"document_id": document, "question": question} for question in found or {_OTHER}]
        connection.execute(sa.insert(questions), rows)


def downgrade() -> None:
    op.drop_table("document_questions")
    connection = op.get_bind()
    for document, stored in connection.execute(
        sa.select(_documents.c.id, _documents.c.processing_nodes)
    ).all():
        nodes = {node: dict(state) for node, state in (stored or {}).items()}
        if any("open_fields" in state for state in nodes.values()):
            for state in nodes.values():
                state.pop("open_fields", None)
            connection.execute(
                sa.update(_documents)
                .where(_documents.c.id == document)
                .values(processing_nodes=nodes)
            )


def _open_fields(connection: sa.Connection, document: Any, node: str) -> list[str]:
    """The checks of the node's latest log entry written by processing that are not OK, by
    name, in their order."""
    version = _log.c.model_version
    output = connection.execute(
        sa.select(_log.c.output)
        .where(
            _log.c.document_id == document,
            _log.c.node == node,
            sa.or_(version.is_(None), version.not_in(_BESIDE)),
        )
        .order_by(_log.c.seq.desc())
        .limit(1)
    ).scalar()
    checks = output.get("fields") if isinstance(output, dict) else None
    if not isinstance(checks, list):
        return []
    names = [
        check["field"]
        for check in checks
        if isinstance(check, dict)
        and isinstance(check.get("field"), str)
        and check.get("outcome") != "ok"
    ]
    return list(dict.fromkeys(names))


def _question(field: str) -> str:
    if field.startswith(_FIELD_PREFIX):
        return _FIELDS
    return field if field in _QUESTIONS else _OTHER
