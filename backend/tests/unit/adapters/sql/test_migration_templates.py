"""The latest list of stored templates revisions work with (`migrations.templates`) knows every
template Lekto stores today, and rewriting them reaches each."""

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, get_args

import sqlalchemy as sa

from lekto.adapters.outbound.sql import tables as t
from lekto.adapters.outbound.sql.migrations import templates
from lekto.adapters.outbound.sql.migrations.templates import (
    ACTION_TEMPLATES_0105,
    Path,
    rewrite_templates_0105,
)
from lekto.core.domain.ids import new_id
from lekto.core.domain.rules import Action

OLD = "{{ facts.credit_note_number }}"
NEW = "{{ facts.invoice_number }}"
NOW = datetime(2026, 1, 2, tzinfo=UTC)
COLUMNS = {
    (table.name, column.name)
    for table in t.metadata.sorted_tables
    for column in table.columns
    if re.search(r"template|pattern", column.name)
}
"""The columns of the schema that hold a template."""


def _latest() -> Mapping[str, tuple[str, ...]]:
    names = [name for name in vars(templates) if re.fullmatch(r"ACTION_TEMPLATES_\d{4}", name)]
    latest: Mapping[str, tuple[str, ...]] = getattr(templates, max(names))
    return latest


def _rename(path: Path) -> Path | None:
    return ("facts", "invoice_number") if path == ("facts", "credit_note_number") else None


def test_the_latest_list_names_the_templates_of_the_actions_as_the_domain_does() -> None:
    """If it fails, an action with a template joined or changed: add a list and a function of
    the revision that brings it, beside the ones here."""
    domain = {action.type: action.TEMPLATES for action in get_args(Action.__value__)}
    assert len(domain) >= 16
    assert _latest() == {action: names for action, names in domain.items() if names}


def test_every_stored_template_is_written_anew() -> None:
    row: dict[str, Any] = {"name": "x", "name_key": "x", "created_at": NOW, "version": 1}
    rows: dict[sa.Table, dict[str, Any]] = {
        t.document_types: row | {"id": new_id(), "title_pattern": OLD},
        t.field_definitions: row
        | {"id": new_id(), "data_type": "text", "is_global": True, "choices": [], "template": OLD},
        t.webhooks: {
            "id": new_id(),
            "owner_id": new_id(),
            "name": "x",
            "url": "https://hooks.example/x",
            "event_types": [],
            "body": "template",
            "body_template": OLD,
            "active": True,
            "failed_streak": 0,
            "created_at": NOW,
            "updated_at": NOW,
            "version": 1,
        },
    }
    fixed: list[Any] = [{"type": "set_field", "value": 7}, {"type": "hide"}, "unreadable"]
    actions = [
        {"type": action} | dict.fromkeys(keys, OLD)
        for action, keys in ACTION_TEMPLATES_0105.items()
    ]
    rows[t.rule_versions] = {
        "rule_id": new_id(),
        "number": 1,
        "name": "x",
        "priority": 100,
        "triggers": [],
        "actions": [*actions, *fixed],
        "created_at": NOW,
    }
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        t.metadata.create_all(connection, tables=list(rows))
        for table, values in rows.items():
            connection.execute(table.insert().values(values))

        rewrite_templates_0105(connection, _rename)

        written = {
            (table, column): connection.scalar(sa.select(t.metadata.tables[table].c[column]))
            for table, column in COLUMNS
        }
        stored = connection.scalar(sa.select(t.rule_versions.c.actions))
    engine.dispose()
    assert len(COLUMNS) >= 3
    assert written == dict.fromkeys(COLUMNS, NEW)
    assert stored == [
        *(
            {"type": action} | dict.fromkeys(keys, NEW)
            for action, keys in ACTION_TEMPLATES_0105.items()
        ),
        *fixed,
    ]
