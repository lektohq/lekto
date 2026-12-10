"""Fewer kinds of facts: six gone, four merged into others

Revision ID: 0095
Revises: 0094
Create Date: 2026-12-10 16:00:00.000000

Lekto no longer knows the mandate reference, the creditor ID, the commercial register number, the
tax number, the VAT ID and "Ihr Zeichen" (`.knowledge/decisions/2026-12-10-lekto-recognises.md`).
"Unser Zeichen", claim and ticket numbers are file references now, credit note numbers invoice
numbers.

- The facts of the gone kinds leave the documents; those of the merged kinds take the new kind.
  Where a document holds a value twice after that, the one a person decided stays (a fact whose
  state is not `found`), else the one already of the new kind (as revision 0071).
- Identifiers of these kinds leave contacts and profiles (none should be left since 0072).
- Rules: a condition on a gone kind leaves every version of the rule, an empty group with it. A
  rule whose current version lost one is disabled and says why; one left without any condition is
  deleted as well. Conditions on a merged kind take the new kind. Lenses lose their criteria on a
  gone kind; criteria on a merged kind take the new one.
- Relations Lekto set or suggested by a fact of a gone kind go unless a person decided them; the
  evidence of the merged kinds names the new kind.
- Every document whose facts changed gets a new version: the search index takes it again.

The downgrade changes nothing: what is gone stays gone.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0095"
down_revision: str | None = "0094"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GONE = (
    "mandate_reference",
    "creditor_id",
    "commercial_register",
    "tax_number",
    "vat_id",
    "your_reference",
)
MERGED = {
    "our_reference": "file_reference",
    "claim_number": "file_reference",
    "ticket_number": "file_reference",
    "credit_note_number": "invoice_number",
}
REASON = "rule_fact_kind_gone"
REASON_TEXT = "a condition on '{kind}', a kind of number Lekto no longer knows, was removed"


def upgrade() -> None:
    bind = op.get_bind()
    touched = _document_facts(bind)
    for name in ("contact_identifiers", "user_identifiers", "user_declined_identifiers"):
        table = sa.table(name, sa.column("kind"))
        bind.execute(table.delete().where(table.c.kind.in_((*GONE, *MERGED))))
    _rules(bind)
    _lenses(bind)
    _relations(bind)
    documents = sa.table("documents", sa.column("id"), sa.column("version", sa.Integer()))
    for chunk in _chunks(sorted(touched, key=str)):
        bind.execute(
            documents.update()
            .where(documents.c.id.in_(chunk))
            .values(version=documents.c.version + 1)
        )


def downgrade() -> None:
    pass


def _chunks(items: list[Any], size: int = 500) -> list[list[Any]]:
    return [items[start : start + size] for start in range(0, len(items), size)]


def _document_facts(bind: sa.Connection) -> set[Any]:
    """The facts of the gone kinds go, those of the merged kinds take the new kind; the
    documents touched."""
    table = sa.table(
        "document_facts",
        sa.column("document_id"),
        sa.column("kind"),
        sa.column("value"),
        sa.column("state"),
    )
    touched = {
        row.document_id
        for row in bind.execute(
            sa.select(table.c.document_id).where(table.c.kind.in_((*GONE, *MERGED))).distinct()
        )
    }
    bind.execute(table.delete().where(table.c.kind.in_(GONE)))
    targets = set(MERGED.values())
    rows = bind.execute(
        sa.select(table.c.document_id, table.c.kind, table.c.value, table.c.state).where(
            table.c.kind.in_((*MERGED, *targets))
        )
    ).all()
    by_key: dict[tuple[Any, str, str], list[Any]] = defaultdict(list)
    for row in rows:
        by_key[(row.document_id, MERGED.get(row.kind, row.kind), row.value)].append(row)
    for (document, target, value), found in by_key.items():
        if all(row.kind == target for row in found):
            continue
        kept = min(found, key=lambda row: (row.state == "found", row.kind != target))
        mine = (table.c.document_id == document) & (table.c.value == value)
        for row in found:
            if row is not kept:
                bind.execute(table.delete().where(mine & (table.c.kind == row.kind)))
        if kept.kind != target:
            bind.execute(
                table.update().where(mine & (table.c.kind == kept.kind)).values(kind=target)
            )
    return touched


def _conditions(data: Any) -> tuple[Any, list[str]]:
    """A tree of conditions without those on a gone kind (and the groups left empty, None if no
    condition is left), the merged kinds named by the new one; the gone kinds it named."""
    gone: list[str] = []

    def walk(node: Any) -> Any:
        if isinstance(node, dict) and ("all" in node or "any" in node):
            mode = "all" if "all" in node else "any"
            items = [item for item in (walk(item) for item in node[mode]) if item is not None]
            return {**node, mode: items} if items else None
        if isinstance(node, dict):
            kind = node.get("fact_kind")
            if kind in GONE:
                gone.append(kind)
                return None
            if kind in MERGED:
                return {**node, "fact_kind": MERGED[kind]}
        return node

    return walk(data), gone


def _rules(bind: sa.Connection) -> None:
    versions = sa.table(
        "rule_versions",
        sa.column("rule_id"),
        sa.column("number"),
        sa.column("conditions", types.json_type()),
    )
    rules = sa.table(
        "rules",
        sa.column("id"),
        sa.column("current_version"),
        sa.column("enabled"),
        sa.column("disabled_reason"),
        sa.column("disabled_reasons", types.json_type()),
        sa.column("deleted_at", types.UtcDateTime()),
    )
    current = {
        row.id: row.current_version
        for row in bind.execute(sa.select(rules.c.id, rules.c.current_version))
    }
    now = datetime.now(UTC)
    for row in bind.execute(
        sa.select(versions.c.rule_id, versions.c.number, versions.c.conditions)
    ).all():
        conditions, gone = _conditions(row.conditions)
        if conditions == row.conditions:
            continue
        where = (versions.c.rule_id == row.rule_id) & (versions.c.number == row.number)
        # A version left without a condition keeps an empty group: the rule is deleted below.
        bind.execute(versions.update().where(where).values(conditions=conditions or {"all": []}))
        if gone and current.get(row.rule_id) == row.number:
            values: dict[str, Any] = {
                "enabled": False,
                "disabled_reason": REASON_TEXT.format(kind=gone[0]),
                "disabled_reasons": [{"code": REASON, "params": {"kind": gone[0]}}],
            }
            if conditions is None:
                values["deleted_at"] = now
            bind.execute(rules.update().where(rules.c.id == row.rule_id).values(values))


def _lenses(bind: sa.Connection) -> None:
    lenses = sa.table("lenses", sa.column("id"), sa.column("filter", types.json_type()))
    for row in bind.execute(sa.select(lenses.c.id, lenses.c.filter)).all():
        data = row.filter
        if not isinstance(data, dict) or not data.get("facts"):
            continue
        facts = [
            {**item, "kind": MERGED.get(item.get("kind"), item.get("kind"))}
            for item in data["facts"]
            if not (isinstance(item, dict) and item.get("kind") in GONE)
        ]
        if facts != data["facts"]:
            bind.execute(
                lenses.update().where(lenses.c.id == row.id).values(filter={**data, "facts": facts})
            )


def _relations(bind: sa.Connection) -> None:
    table = sa.table(
        "document_relations",
        sa.column("newer_id"),
        sa.column("older_id"),
        sa.column("origin"),
        sa.column("state"),
        sa.column("decided_by"),
        sa.column("decided_at", types.UtcDateTime()),
        sa.column("evidence", types.json_type()),
    )
    for row in bind.execute(sa.select(*table.c)).all():
        evidence = row.evidence if isinstance(row.evidence, dict) else {}
        kind = evidence.get("fact_kind")
        where = (table.c.newer_id == row.newer_id) & (table.c.older_id == row.older_id)
        if kind in GONE:
            undecided = row.decided_by is None and row.decided_at is None
            if row.origin == "lekto" and row.state != "rejected" and undecided:
                bind.execute(table.delete().where(where))
        elif kind in MERGED:
            bind.execute(
                table.update().where(where).values(evidence={**evidence, "fact_kind": MERGED[kind]})
            )
