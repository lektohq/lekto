"""Resubmission, retention periods and dates, and the state "hidden"

Revision ID: 0105
Revises: 0104
Create Date: 2026-12-15 00:00:00.000000

A document gets a resubmission, a retention date and the state "hidden"; types, type groups and
document tags a retention period (`.knowledge/plans/resubmission.md`,
`.knowledge/plans/retention.md`):

- `documents`: `resubmission_on`, `_note`, `_at`, `_by`, `_rule_id`; `retain_until`,
  `retention_origin`, `_source_id`, `_by`, `_at`; `hidden_at`, `_by`, `_rule_id`,
  `_rule_version`. Partial indexes on the days and on `hidden_at`. Null for every document.
- `document_types.retention`, `tags.retention`: the period; null for every type and tag.

The upgrade changes no document, rule or master data, and starts no job: a document gets its
retention date once a period holds for it and it is done, or changes.

The downgrade leaves nothing the version before cannot read. It refuses while a rule (not
deleted) counts from the resubmission or the retention date, sets a resubmission, hides, puts into
the trash or has a condition on them: delete such rules first; and while a bulk action to resubmit,
hide or show documents is queued or running: wait for it. It deletes the rules deleted before with
such a version, with their versions, date marks and applications, and the finished bulk actions of
those kinds, and the jobs of the retention dates with the subscription that follows the documents
to them. It puts the documents a rule put into the trash there as deleted, forgets which events of
the two dates went out, takes `document.hidden` and `document.unhidden` out of the webhooks and the
outbox, the states and the conditions on the new fields out of the lenses' filters (a lens finds
more after, never less: an `any` group or a negated group with such a condition goes whole), and
drops the columns with what they hold.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0105"
down_revision: str | None = "0104"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DOCUMENT_COLUMNS: tuple[tuple[str, sa.types.TypeEngine[Any]], ...] = (
    ("resubmission_on", sa.Date()),
    ("resubmission_note", sa.Text()),
    ("resubmission_at", types.UtcDateTime()),
    ("resubmission_by", sa.Uuid()),
    ("resubmission_rule_id", sa.Uuid()),
    ("retain_until", sa.Date()),
    ("retention_origin", sa.Text()),
    ("retention_source_id", sa.Uuid()),
    ("retention_by", sa.Uuid()),
    ("retention_at", types.UtcDateTime()),
    ("hidden_at", types.UtcDateTime()),
    ("hidden_by", sa.Uuid()),
    ("hidden_rule_id", sa.Uuid()),
    ("hidden_rule_version", sa.Integer()),
)
_INDEXED = ("resubmission_on", "retain_until", "hidden_at")

_NEW_BASES = {"resubmission", "retention"}
_NEW_ACTIONS = {"set_resubmission", "hide", "trash"}
_NEW_CONDITIONS = {"resubmission", "retention", "hidden"}
_NEW_EVENTS = ("document.hidden", "document.unhidden")
_NEW_JOBS = ("retention.compute", "retention.source")
_NEW_SUBSCRIBER = "retention"
_LENS_KEYS = ("hidden", "expired", "resubmitted")
_NEW_BULK_KINDS = {"resubmit", "hide", "unhide"}
_RULE_PARTS = ("rule_date_marks", "rule_applications", "title_pattern_rules", "rule_versions")

_rules = sa.table("rules", sa.column("id", sa.Uuid()), sa.column("deleted_at", types.UtcDateTime()))
_versions = sa.table(
    "rule_versions",
    sa.column("rule_id", sa.Uuid()),
    sa.column("number", sa.Integer()),
    sa.column("name", sa.Text()),
    sa.column("conditions", types.json_type()),
    sa.column("actions", types.json_type()),
    sa.column("date", types.json_type()),
)
_webhooks = sa.table(
    "webhooks", sa.column("id", sa.Uuid()), sa.column("event_types", types.json_type())
)
_lenses = sa.table("lenses", sa.column("id", sa.Uuid()), sa.column("filter", types.json_type()))
_bulk = sa.table(
    "bulk_operations",
    sa.column("id", sa.Uuid()),
    sa.column("status", sa.Text()),
    sa.column("action", types.json_type()),
)


def upgrade() -> None:
    # SQLite adds each column in place.
    for name, type_ in _DOCUMENT_COLUMNS:
        op.add_column("documents", sa.Column(name, type_, nullable=True))
    for name in _INDEXED:
        op.create_index(
            f"ix_documents_{name}",
            "documents",
            [name],
            sqlite_where=sa.text(f"{name} IS NOT NULL"),
            postgresql_where=sa.text(f"{name} IS NOT NULL"),
        )
    op.add_column("document_types", sa.Column("retention", types.json_type(), nullable=True))
    op.add_column("tags", sa.Column("retention", types.json_type(), nullable=True))


def downgrade() -> None:
    connection = op.get_bind()
    deleted_rules = _rules_to_delete(connection)
    new_bulk = _bulk_to_delete(connection)
    _delete_rules(connection, deleted_rules)
    _delete(connection, _bulk, _bulk.c.id, new_bulk)
    connection.execute(
        sa.text("UPDATE documents SET trash_reason = 'deleted' WHERE trash_reason = 'rule'")
    )
    connection.execute(
        sa.text("DELETE FROM date_event_marks WHERE source IN ('resubmission', 'retention')")
    )
    connection.execute(
        sa.text("DELETE FROM outbox WHERE type IN ('document.hidden', 'document.unhidden')")
    )
    connection.execute(
        sa.text("DELETE FROM jobs WHERE kind IN :kinds").bindparams(
            sa.bindparam("kinds", _NEW_JOBS, expanding=True)
        )
    )
    for table, column in (("event_retries", "subscriber"), ("event_subscriptions", "name")):
        connection.execute(
            sa.text(f"DELETE FROM {table} WHERE {column} = :name"), {"name": _NEW_SUBSCRIBER}
        )
    for id, kinds in connection.execute(sa.select(_webhooks.c.id, _webhooks.c.event_types)):
        kept = [kind for kind in kinds or [] if kind not in _NEW_EVENTS]
        if kept != list(kinds or []):
            connection.execute(
                _webhooks.update().where(_webhooks.c.id == id).values(event_types=kept)
            )
    for id, filter in connection.execute(sa.select(_lenses.c.id, _lenses.c.filter)):
        if not isinstance(filter, dict):
            continue
        kept_filter = {key: value for key, value in filter.items() if key not in _LENS_KEYS}
        if kept_filter.get("conditions") is not None:
            kept_filter["conditions"] = _without_new_conditions(kept_filter["conditions"])
        if kept_filter != filter:
            connection.execute(
                _lenses.update().where(_lenses.c.id == id).values(filter=kept_filter)
            )
    op.drop_column("tags", "retention")
    op.drop_column("document_types", "retention")
    for name in _INDEXED:
        op.drop_index(f"ix_documents_{name}", table_name="documents")
    # Dropped in place, not as batch operations.
    for name, _ in reversed(_DOCUMENT_COLUMNS):
        op.drop_column("documents", name)


def _rules_to_delete(connection: sa.Connection) -> list[Any]:
    """The ids of the rules deleted with a version the version before cannot read; RuntimeError
    naming the rules not deleted that have one."""
    rows = connection.execute(
        sa.select(
            _versions.c.rule_id,
            _versions.c.name,
            _versions.c.conditions,
            _versions.c.actions,
            _versions.c.date,
            _rules.c.deleted_at,
        )
        .select_from(_versions.join(_rules, _rules.c.id == _versions.c.rule_id))
        .order_by(_versions.c.rule_id, _versions.c.number)
    )
    kept: set[str] = set()
    deleted: dict[Any, None] = {}
    for row in rows:
        if not (
            (row.date or {}).get("base") in _NEW_BASES
            or any(_new_action(action) for action in row.actions or [])
            or _new_condition(row.conditions)
        ):
            continue
        if row.deleted_at is None:
            kept.add(row.name)
        else:
            deleted[row.rule_id] = None
    if kept:
        raise RuntimeError(
            "rules count from the resubmission or the retention date, set a resubmission, hide, "
            "put into the trash or have a condition on them, which the version before cannot "
            f"read: delete them first: {', '.join(sorted(kept))}"
        )
    return list(deleted)


def _bulk_to_delete(connection: sa.Connection) -> list[Any]:
    """The ids of the bulk actions of a new kind, all finished; RuntimeError if one is not."""
    new = [
        row
        for row in connection.execute(sa.select(_bulk.c.id, _bulk.c.status, _bulk.c.action))
        if isinstance(row.action, dict) and row.action.get("kind") in _NEW_BULK_KINDS
    ]
    running = [row for row in new if row.status not in ("done", "failed")]
    if running:
        raise RuntimeError(
            f"{len(running)} bulk actions to resubmit, hide or show documents are queued or "
            "running, which the version before cannot read: wait for them to finish"
        )
    return [row.id for row in new]


def _delete_rules(connection: sa.Connection, rules: list[Any]) -> None:
    """The rules, with what hangs on them; the foreign keys cascade only where they are on."""
    for name in _RULE_PARTS:
        table = sa.table(name, sa.column("rule_id", sa.Uuid()))
        _delete(connection, table, table.c.rule_id, rules)
    _delete(connection, _rules, _rules.c.id, rules)


def _delete(
    connection: sa.Connection, table: sa.TableClause, column: sa.ColumnElement[Any], ids: list[Any]
) -> None:
    for start in range(0, len(ids), 500):
        connection.execute(table.delete().where(column.in_(ids[start : start + 500])))


def _without_new_conditions(tree: object) -> object:
    """A tree of conditions without those on a new field, so that the lens finds more, never
    less: a condition that goes counts as met. It falls from an `all` group; an `any` group with
    one that goes, and a negated group (`"not": true`) with one anywhere in it, fall whole; a
    group left empty falls from its parent by the same rule. None if no condition is left."""
    if isinstance(tree, dict) and ("all" in tree or "any" in tree):
        mode = "all" if "all" in tree else "any"
        if tree.get("not") and _new_condition(tree):
            return None
        items = []
        for child in tree[mode] or []:
            kept = _without_new_conditions(child)
            if kept is not None:
                items.append(kept)
            elif mode == "any" and _new_condition(child):
                return None
        return {**tree, mode: items} if items else None
    if isinstance(tree, dict) and tree.get("field") in _NEW_CONDITIONS:
        return None
    return tree


def _new_action(action: object) -> bool:
    if not isinstance(action, dict):
        return False
    if action.get("type") in _NEW_ACTIONS:
        return True
    return action.get("type") == "condition" and _new_condition(action.get("conditions"))


def _new_condition(tree: object) -> bool:
    """Whether a tree of conditions (any JSON) names a new condition field."""
    if isinstance(tree, dict):
        if tree.get("field") in _NEW_CONDITIONS:
            return True
        return any(_new_condition(value) for value in tree.values())
    if isinstance(tree, list):
        return any(_new_condition(item) for item in tree)
    return False
