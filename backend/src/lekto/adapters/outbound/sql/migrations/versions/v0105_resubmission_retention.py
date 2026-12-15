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

The downgrade refuses while a rule counts from the resubmission or the retention date, sets a
resubmission, hides, puts into the trash or has a condition on them: delete such rules first.
It puts the documents a rule put into the trash there as deleted, forgets which events of the
two dates went out, takes `document.hidden` and `document.unhidden` out of the webhooks and the
outbox, the states out of the lenses' filters, and drops the columns with what they hold.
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
_LENS_KEYS = ("hidden", "expired", "resubmitted")

_rules = sa.table("rules", sa.column("id", sa.Uuid()), sa.column("deleted_at", types.UtcDateTime()))
_versions = sa.table(
    "rule_versions",
    sa.column("rule_id", sa.Uuid()),
    sa.column("name", sa.Text()),
    sa.column("conditions", types.json_type()),
    sa.column("actions", types.json_type()),
    sa.column("date", types.json_type()),
)
_webhooks = sa.table(
    "webhooks", sa.column("id", sa.Uuid()), sa.column("event_types", types.json_type())
)
_lenses = sa.table("lenses", sa.column("id", sa.Uuid()), sa.column("filter", types.json_type()))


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
    _refuse_new_rules(connection)
    connection.execute(
        sa.text("UPDATE documents SET trash_reason = 'deleted' WHERE trash_reason = 'rule'")
    )
    connection.execute(
        sa.text("DELETE FROM date_event_marks WHERE source IN ('resubmission', 'retention')")
    )
    connection.execute(
        sa.text("DELETE FROM outbox WHERE type IN ('document.hidden', 'document.unhidden')")
    )
    for id, kinds in connection.execute(sa.select(_webhooks.c.id, _webhooks.c.event_types)):
        kept = [kind for kind in kinds or [] if kind not in _NEW_EVENTS]
        if kept != list(kinds or []):
            connection.execute(
                _webhooks.update().where(_webhooks.c.id == id).values(event_types=kept)
            )
    for id, filter in connection.execute(sa.select(_lenses.c.id, _lenses.c.filter)):
        if filter and any(key in filter for key in _LENS_KEYS):
            kept_filter = {key: value for key, value in filter.items() if key not in _LENS_KEYS}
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


def _refuse_new_rules(connection: sa.Connection) -> None:
    """RuntimeError naming the rules (not deleted) one of whose versions the version before
    cannot read."""
    rows = connection.execute(
        sa.select(_versions.c.name, _versions.c.conditions, _versions.c.actions, _versions.c.date)
        .select_from(_versions.join(_rules, _rules.c.id == _versions.c.rule_id))
        .where(_rules.c.deleted_at.is_(None))
    )
    names = sorted(
        {
            row.name
            for row in rows
            if (row.date or {}).get("base") in _NEW_BASES
            or any(_new_action(action) for action in row.actions or [])
            or _new_condition(row.conditions)
        }
    )
    if names:
        raise RuntimeError(
            "rules count from the resubmission or the retention date, set a resubmission, hide, "
            "put into the trash or have a condition on them, which the version before cannot "
            f"read: delete them first: {', '.join(names)}"
        )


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
