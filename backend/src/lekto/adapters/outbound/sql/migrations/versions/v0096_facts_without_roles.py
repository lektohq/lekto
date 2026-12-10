"""Facts without roles

Revision ID: 0096
Revises: 0095
Create Date: 2026-12-10 18:00:00.000000

A fact is its kind and its value; its kind says what it does (`identifiers.Capability`), no role
per document any more (`.knowledge/architecture/fact-kinds-and-relation-sources.md`).

- `document_facts` loses the column `role`.
- Rules: conditions lose `fact_role`. A rule whose current version asked for a number the
  document refers to (`refers`) now finds every number of the kind: it is disabled and says why.
  Templates (rule actions, webhook bodies) write `facts.<kind>` for `facts.refers.<kind>`.
- Lenses: a criterion with a role and no kind goes, the others lose the role; one twice stays once.
- Relations Lekto made by a shared file reference (evidence `thread`) rest on a fact now.

The search index keeps its tokens (`kind|value|*`): no document gets a new version. The downgrade
gives every fact the role `own` back and changes nothing else.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0096"
down_revision: str | None = "0095"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REFERS = "refers"
REFERS_PATH = "facts.refers."
REASON = "rule_fact_role_gone"
REASON_TEXT = "a condition on '{kind}' no longer tells a number the document refers to"


def upgrade() -> None:
    bind = op.get_bind()
    with op.batch_alter_table("document_facts") as batch:
        batch.drop_column("role")
    _rules(bind)
    _webhooks(bind)
    _lenses(bind)
    _relations(bind)


def downgrade() -> None:
    with op.batch_alter_table("document_facts") as batch:
        batch.add_column(sa.Column("role", sa.Text(), nullable=False, server_default="own"))
    with op.batch_alter_table("document_facts") as batch:
        batch.alter_column("role", server_default=None)


def _conditions(data: Any) -> tuple[Any, list[str]]:
    """A tree of conditions without `fact_role`; the kinds of those that asked for `refers`."""
    referred: list[str] = []

    def walk(node: Any) -> Any:
        if isinstance(node, dict) and ("all" in node or "any" in node):
            mode = "all" if "all" in node else "any"
            return {**node, mode: [walk(item) for item in node[mode]]}
        if isinstance(node, dict) and "fact_role" in node:
            if node["fact_role"] == REFERS:
                referred.append(str(node.get("fact_kind")))
            return {key: value for key, value in node.items() if key != "fact_role"}
        return node

    return walk(data), referred


def _written(data: Any) -> Any:
    """Every text in `data` with `facts.<kind>` for `facts.refers.<kind>`."""
    if isinstance(data, str):
        return data.replace(REFERS_PATH, "facts.")
    if isinstance(data, list):
        return [_written(item) for item in data]
    if isinstance(data, dict):
        return {key: _written(value) for key, value in data.items()}
    return data


def _rules(bind: sa.Connection) -> None:
    versions = sa.table(
        "rule_versions",
        sa.column("rule_id"),
        sa.column("number"),
        sa.column("conditions", types.json_type()),
        sa.column("actions", types.json_type()),
    )
    rules = sa.table(
        "rules",
        sa.column("id"),
        sa.column("current_version"),
        sa.column("enabled"),
        sa.column("disabled_reason"),
        sa.column("disabled_reasons", types.json_type()),
    )
    current = {
        row.id: row.current_version
        for row in bind.execute(sa.select(rules.c.id, rules.c.current_version))
    }
    for row in bind.execute(
        sa.select(versions.c.rule_id, versions.c.number, versions.c.conditions, versions.c.actions)
    ).all():
        conditions, referred = _conditions(row.conditions)
        actions = _written(row.actions)
        if conditions == row.conditions and actions == row.actions:
            continue
        where = (versions.c.rule_id == row.rule_id) & (versions.c.number == row.number)
        bind.execute(versions.update().where(where).values(conditions=conditions, actions=actions))
        if referred and current.get(row.rule_id) == row.number:
            bind.execute(
                rules.update()
                .where(rules.c.id == row.rule_id)
                .values(
                    enabled=False,
                    disabled_reason=REASON_TEXT.format(kind=referred[0]),
                    disabled_reasons=[{"code": REASON, "params": {"kind": referred[0]}}],
                )
            )


def _webhooks(bind: sa.Connection) -> None:
    webhooks = sa.table("webhooks", sa.column("id"), sa.column("body_template", sa.Text()))
    for row in bind.execute(
        sa.select(webhooks.c.id, webhooks.c.body_template).where(
            webhooks.c.body_template.contains(REFERS_PATH)
        )
    ).all():
        bind.execute(
            webhooks.update()
            .where(webhooks.c.id == row.id)
            .values(body_template=_written(row.body_template))
        )


def _lenses(bind: sa.Connection) -> None:
    lenses = sa.table("lenses", sa.column("id"), sa.column("filter", types.json_type()))
    for row in bind.execute(sa.select(lenses.c.id, lenses.c.filter)).all():
        data = row.filter
        if not isinstance(data, dict) or not data.get("facts"):
            continue
        facts: list[Any] = []
        for item in data["facts"]:
            if not isinstance(item, dict) or not item.get("kind"):
                continue
            kept = {key: value for key, value in item.items() if key != "role"}
            if kept not in facts:
                facts.append(kept)
        if facts != data["facts"]:
            bind.execute(
                lenses.update().where(lenses.c.id == row.id).values(filter={**data, "facts": facts})
            )


def _relations(bind: sa.Connection) -> None:
    table = sa.table(
        "document_relations",
        sa.column("newer_id"),
        sa.column("older_id"),
        sa.column("evidence", types.json_type()),
    )
    for row in bind.execute(sa.select(*table.c)).all():
        evidence = row.evidence if isinstance(row.evidence, dict) else {}
        if evidence.get("kind") != "thread":
            continue
        where = (table.c.newer_id == row.newer_id) & (table.c.older_id == row.older_id)
        bind.execute(table.update().where(where).values(evidence={**evidence, "kind": "fact"}))
