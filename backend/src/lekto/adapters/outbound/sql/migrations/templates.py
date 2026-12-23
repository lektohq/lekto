"""The templates Lekto stores, for revisions that change what a template may name: where they
are, the paths of the values they name and how a path is written anew.

A revision that uses this module relies on what it does as it stands; it grows by new functions
and keeps what each does (`migrations/__init__.py`: revisions keep their own copies). What a
name ends in is the revision whose schema it knows; a revision takes the latest one before it.
When a template joins the schema, a new list and a new function join these.

As of revision 0099 (`ACTION_TEMPLATES`, `action_templates`, `renamed_actions`,
`rewrite_templates`, `current_templates`):

- Rule actions, in every version of a rule: a title's template (`set_title`), a review's reason
  (`force_review`), a field's value given as text (`set_field`).
- A webhook's body (`webhooks.body_template`).
- A document type's title pattern (`document_types.title_pattern`); the type's rule carries it
  as its title's template (`title_pattern_rules`).

As of revision 0105 (`ACTION_TEMPLATES_0105`, `rewrite_templates_0105`), besides:

- A notification's title and text (`notify`) and a resubmission's note (`set_resubmission`).
- The template of a computed field (`field_definitions.template`).
"""

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from typing import Any

import sqlalchemy as sa
from liquid import parse
from liquid.exceptions import LiquidError

from lekto.adapters.outbound.sql import types

type Path = tuple[str, ...]
"""The names a template reaches a value by (`facts.invoice_number`: `("facts",
"invoice_number")`), up to an index or a variable as a key (`facts.list[0]`: `("facts",
"list")`)."""

type Rename = Callable[[Path], Path | None]
"""The path a path is written as from now on; None leaves it."""

ACTION_TEMPLATES: Mapping[str, str] = {
    "set_title": "template",
    "force_review": "reason",
    "set_field": "value",
}
"""The key of the template in a stored rule action, by the action's type, as of revision 0099."""

ACTION_TEMPLATES_0105: Mapping[str, tuple[str, ...]] = {
    **{action: (key,) for action, key in ACTION_TEMPLATES.items()},
    "notify": ("title", "text"),
    "set_resubmission": ("note",),
}
"""The keys of the templates in a stored rule action, by the action's type, as of revision
0105."""

_NAME = re.compile(r"[A-Za-z_][\w-]*")
_SEGMENT = re.compile(
    r"""\s*(?:\.\s*(?P<dot>[\w-]+)|\[\s*(?:'(?P<single>[^']*)'|"(?P<double>[^"]*)")\s*\])"""
)
_WORD = re.compile(r"[A-Za-z_]\w*")


def paths(template: str) -> list[Path]:
    """The paths of the values `template` names, as Liquid's analysis gives them; none for a
    template that does not parse."""
    return [path for path, _ in _places(template)]


def renamed(template: str, rename: Rename) -> str:
    """`template` with every path `rename` gives anew written so, at the places Liquid's
    analysis gives; text, strings and raw blocks stay. A template that does not parse stays as
    it is, so does a path written in a way not read here."""
    pieces: list[str] = []
    end = len(template)
    for path, start in sorted(_places(template), key=lambda place: place[1], reverse=True):
        new = rename(path)
        if new is None or new == path:
            continue
        stop = _end_of(template, start, path)
        if stop is None or stop > end:
            continue
        pieces += [template[stop:end], _written(new)]
        end = start
    return "".join([template[:end], *reversed(pieces)])


def action_templates(action: Any) -> dict[str, str]:
    """The templates of a stored rule action, by their key (`ACTION_TEMPLATES`)."""
    if not isinstance(action, dict):
        return {}
    key = ACTION_TEMPLATES.get(str(action.get("type")))
    if key is None or not isinstance(action.get(key), str):
        return {}
    return {key: action[key]}


def renamed_actions(actions: Any, rename: Rename) -> Any:
    """Stored rule actions with their templates `renamed`; anything else stays."""
    if not isinstance(actions, list):
        return actions
    return [
        {**action, **{key: renamed(text, rename) for key, text in templates.items()}}
        if (templates := action_templates(action))
        else action
        for action in actions
    ]


def rewrite_templates(bind: sa.Connection, rename: Rename) -> None:
    """Every template stored as of revision 0099 with the paths `rename` gives anew: the actions
    of every version of every rule, every webhook's body and every document type's title
    pattern."""
    _rewrite_actions(bind, lambda actions: renamed_actions(actions, rename))
    _rewrite_column(bind, "webhooks", "body_template", rename)
    _rewrite_column(bind, "document_types", "title_pattern", rename)


def rewrite_templates_0105(bind: sa.Connection, rename: Rename) -> None:
    """Every template stored as of revision 0105 with the paths `rename` gives anew: those of
    `rewrite_templates`, the actions by `ACTION_TEMPLATES_0105`, and every field's template."""

    def write(action: Any) -> Any:
        if not isinstance(action, dict):
            return action
        keys = ACTION_TEMPLATES_0105.get(str(action.get("type")), ())
        texts = {key: text for key in keys if isinstance(text := action.get(key), str)}
        return {**action, **{key: renamed(text, rename) for key, text in texts.items()}}

    _rewrite_actions(
        bind,
        lambda actions: [write(item) for item in actions] if isinstance(actions, list) else actions,
    )
    _rewrite_column(bind, "webhooks", "body_template", rename)
    _rewrite_column(bind, "document_types", "title_pattern", rename)
    _rewrite_column(bind, "field_definitions", "template", rename)


def current_templates(bind: sa.Connection) -> Iterator[tuple[Any, list[str]]]:
    """Each rule that is not deleted, with the templates of its current version, as of revision
    0099."""
    rules = sa.table(
        "rules", sa.column("id"), sa.column("current_version"), sa.column("deleted_at")
    )
    versions = sa.table(
        "rule_versions",
        sa.column("rule_id"),
        sa.column("number", sa.Integer()),
        sa.column("actions", types.json_type()),
    )
    query = (
        sa.select(rules.c.id, versions.c.actions)
        .select_from(
            rules.join(
                versions,
                (versions.c.rule_id == rules.c.id) & (versions.c.number == rules.c.current_version),
            )
        )
        .where(rules.c.deleted_at.is_(None))
    )
    for row in bind.execute(query).all():
        actions = row.actions if isinstance(row.actions, list) else []
        yield row.id, [text for action in actions for text in action_templates(action).values()]


def _rewrite_actions(bind: sa.Connection, write: Callable[[Any], Any]) -> None:
    """Store the actions of every version of every rule as `write` gives them."""
    versions = sa.table(
        "rule_versions",
        sa.column("rule_id"),
        sa.column("number", sa.Integer()),
        sa.column("actions", types.json_type()),
    )
    query = sa.select(versions.c.rule_id, versions.c.number, versions.c.actions)
    for version in bind.execute(query).all():
        actions = write(version.actions)
        if actions != version.actions:
            where = (versions.c.rule_id == version.rule_id) & (versions.c.number == version.number)
            bind.execute(versions.update().where(where).values(actions=actions))


def _rewrite_column(bind: sa.Connection, name: str, column: str, rename: Rename) -> None:
    """Store the templates in `column` of the table `name` `renamed`."""
    table = sa.table(name, sa.column("id"), sa.column(column, sa.Text()))
    texts = sa.select(table.c.id, table.c[column]).where(table.c[column].is_not(None))
    for id, text in bind.execute(texts).all():
        new = renamed(text, rename)
        if new != text:
            bind.execute(table.update().where(table.c.id == id).values({column: new}))


def _places(template: str) -> Iterable[tuple[Path, int]]:
    """The paths a template names, each with where it begins."""
    try:
        found = parse(template).analyze().globals
    except LiquidError:
        return []
    places: list[tuple[Path, int]] = []
    for variables in found.values():
        for variable in variables:
            names: list[str] = []
            for segment in variable["segments"]:
                if not isinstance(segment, str):
                    break
                names.append(segment)
            if names:
                places.append((tuple(names), variable["start_index"]))
    return places


def _end_of(template: str, start: int, path: Path) -> int | None:
    """Where `path`, written from `start`, ends; None if it is not written there so."""
    head = _NAME.match(template, start)
    if head is None or head.group() != path[0]:
        return None
    end = head.end()
    for name in path[1:]:
        segment = _SEGMENT.match(template, end)
        if segment is None:
            return None
        written = [value for value in segment.group("dot", "single", "double") if value is not None]
        if written != [name]:
            return None
        end = segment.end()
    return end


def _written(path: Path) -> str:
    """A path as a template writes it: `facts.invoice_number`, `x["a b"]` for a name that is no
    word."""
    head, *rest = path
    return head + "".join(f".{name}" if _WORD.fullmatch(name) else f'["{name}"]' for name in rest)
