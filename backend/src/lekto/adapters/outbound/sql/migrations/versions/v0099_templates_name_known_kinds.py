"""Templates and condition steps name the kinds of facts Lekto knows

Revision ID: 0099
Revises: 0098
Create Date: 2026-12-11 14:00:00.000000

Every stored template (`migrations.templates`: rule actions of every version, webhook bodies,
title patterns of document types) is written as revisions 0095 and 0096 wrote conditions:

- `facts.<kind>` for `facts.refers.<kind>`;
- the new kind for a merged one: `facts.file_reference` for `facts.our_reference`,
  `facts.claim_number` and `facts.ticket_number`, `facts.invoice_number` for
  `facts.credit_note_number`.

A type's title pattern and its rule's template are written alike and stay the same.

The conditions of a rule's condition steps (`{"type": "condition"}` among its actions, in every
version) are written as 0095 and 0096 wrote the rule's own: a condition on a gone kind goes, an
empty group with it; a merged kind is named by the new one; `fact_role` goes. A step left without
any condition stays, without conditions (`"conditions": null`), as a version's own: it lets no
document through, and its version matches none and is neither saved, applied nor switched on.

An enabled rule whose current version lost a condition on a gone kind or asked for a number the
document refers to in a step, or writes a gone kind in a template (`facts.vat_id`), is disabled
and says why, as 0095 and 0096 say it; the template stays. So is the rule of a title pattern that
writes one: it is on again once the type's pattern names nothing Lekto does not know. A rule
disabled before or deleted keeps its state and its reason.

An active webhook whose body (`template`) writes a gone kind is switched off and says why, as
Lekto switches off one that keeps failing; its body stays, and switching it on checks the body
again. One switched off before keeps its state and its reason.

A version 0095 left without any condition kept an empty group (`{"all": []}`), which reads as no
rule; it has none now (`rule_versions.conditions` NULL): its conditions were dropped by the
update, it matches no document and is neither saved nor applied.

The downgrade writes the empty group back where a version has no conditions, and takes out a
condition step without any: the code before reads neither, and an empty group in a step would
leave the current version of a rule that is only disabled unreadable. A rule disabled for it
stays disabled; the rest stays: what is gone stays gone.
"""

from collections.abc import Callable, Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types
from lekto.adapters.outbound.sql.migrations.templates import (
    Path,
    current_templates,
    paths,
    rewrite_templates,
)

revision: str = "0099"
down_revision: str | None = "0098"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FACTS = "facts"
REFERS = "refers"
STEP = "condition"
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
EMPTY: dict[str, list[Any]] = {"all": []}
"""What 0095 left of the conditions of a version without any."""
TEMPLATE_GONE = "rule_template_fact_kind_gone"
WEBHOOK_GONE = "webhook_template_fact_kind_gone"
CONDITION_GONE = "rule_fact_kind_gone"
ROLE_GONE = "rule_fact_role_gone"
REASON_TEXTS = {
    TEMPLATE_GONE: "a template writes '{kind}', a kind of number Lekto no longer knows",
    CONDITION_GONE: "a condition on '{kind}', a kind of number Lekto no longer knows, was removed",
    ROLE_GONE: "a condition on '{kind}' no longer tells a number the document refers to",
}

type Why = tuple[str, str]
"""Why a rule is disabled: the code of the reason and the kind it names."""


def upgrade() -> None:
    bind = op.get_bind()
    with op.batch_alter_table("rule_versions") as batch:
        batch.alter_column("conditions", existing_type=types.json_type(), nullable=True)
    _dropped_conditions(bind)
    rewrite_templates(bind, _renamed)
    _disable_rules(bind, _condition_steps(bind))
    _disable_webhooks(bind)


def downgrade() -> None:
    bind = op.get_bind()
    versions = _version_conditions()
    bind.execute(versions.update().where(versions.c.conditions.is_(None)).values(conditions=EMPTY))
    with op.batch_alter_table("rule_versions") as batch:
        batch.alter_column("conditions", existing_type=types.json_type(), nullable=False)
    _write_actions(bind, _without_dropped_steps)


def _version_conditions() -> sa.TableClause:
    return sa.table(
        "rule_versions",
        sa.column("rule_id"),
        sa.column("number", sa.Integer()),
        sa.column("conditions", types.json_type()),
    )


def _dropped_conditions(bind: sa.Connection) -> None:
    """A version 0095 left the empty group (`EMPTY`) has no conditions (NULL)."""
    versions = _version_conditions()
    query = sa.select(versions.c.rule_id, versions.c.number, versions.c.conditions)
    for row in bind.execute(query).all():
        if row.conditions == EMPTY:
            where = (versions.c.rule_id == row.rule_id) & (versions.c.number == row.number)
            bind.execute(versions.update().where(where).values(conditions=None))


def _renamed(path: Path) -> Path | None:
    """`facts.<kind>` for `facts.refers.<kind>`, the new kind for a merged one."""
    if path[:1] != (FACTS,):
        return None
    new = path
    if new[1:2] == (REFERS,) and len(new) > 2:
        new = (FACTS, *new[2:])
    if len(new) > 1 and new[1] in MERGED:
        new = (FACTS, MERGED[new[1]], *new[2:])
    return None if new == path else new


def _gone(templates: list[str]) -> str | None:
    """The first gone kind the templates write."""
    for template in templates:
        for path in paths(template):
            if path[:1] == (FACTS,) and path[1:2] and path[1] in GONE:
                return path[1]
    return None


def _conditions(data: Any) -> tuple[Any, list[Why]]:
    """A tree of conditions without those on a gone kind (and the groups left empty, None if no
    condition is left), the merged kinds named by the new one, without `fact_role`; why a rule
    is disabled for it: a gone kind, a number the document refers to."""
    why: list[Why] = []

    def walk(node: Any) -> Any:
        if isinstance(node, dict) and ("all" in node or "any" in node):
            mode = "all" if "all" in node else "any"
            items = [item for item in (walk(item) for item in node[mode]) if item is not None]
            return {**node, mode: items} if items else None
        if not isinstance(node, dict):
            return node
        kind = node.get("fact_kind")
        if kind in GONE:
            why.append((CONDITION_GONE, kind))
            return None
        if kind in MERGED:
            kind = MERGED[kind]
            node = {**node, "fact_kind": kind}
        if "fact_role" in node:
            if node["fact_role"] == REFERS:
                why.append((ROLE_GONE, str(kind)))
            node = {key: value for key, value in node.items() if key != "fact_role"}
        return node

    return walk(data), why


def _steps(actions: Any) -> tuple[Any, list[Why]]:
    """Stored actions with the conditions of their condition steps written anew (a step left
    without a condition has none: null); why a rule is disabled for them."""
    if not isinstance(actions, list):
        return actions, []
    kept: list[Any] = []
    why: list[Why] = []
    for action in actions:
        if isinstance(action, dict) and action.get("type") == STEP:
            conditions, found = _conditions(action.get("conditions"))
            why += found
            action = {**action, "conditions": conditions}
        kept.append(action)
    return kept, why


def _without_dropped_steps(actions: Any) -> tuple[Any, list[Why]]:
    """Stored actions without the condition steps that have no conditions (the downgrade)."""
    if not isinstance(actions, list):
        return actions, []
    return [
        action
        for action in actions
        if not (
            isinstance(action, dict)
            and action.get("type") == STEP
            and action.get("conditions") is None
        )
    ], []


def _condition_steps(bind: sa.Connection) -> dict[Any, Why]:
    """Write the condition steps of every rule version anew; why each rule whose current version
    changed so is disabled."""
    rules = sa.table("rules", sa.column("id"), sa.column("current_version", sa.Integer()))
    current = dict(bind.execute(sa.select(rules.c.id, rules.c.current_version)).all())
    why: dict[Any, Why] = {}
    for rule, number, found in _write_actions(bind, _steps):
        if found and current.get(rule) == number:
            why[rule] = found[0]
    return why


def _write_actions(
    bind: sa.Connection, write: Callable[[Any], tuple[Any, list[Why]]]
) -> list[tuple[Any, int, list[Why]]]:
    """Write the actions of every rule version as `write` gives them; the versions it changed,
    with why."""
    versions = sa.table(
        "rule_versions",
        sa.column("rule_id"),
        sa.column("number", sa.Integer()),
        sa.column("actions", types.json_type()),
    )
    changed: list[tuple[Any, int, list[Why]]] = []
    query = sa.select(versions.c.rule_id, versions.c.number, versions.c.actions)
    for row in bind.execute(query).all():
        actions, found = write(row.actions)
        if actions == row.actions:
            continue
        where = (versions.c.rule_id == row.rule_id) & (versions.c.number == row.number)
        bind.execute(versions.update().where(where).values(actions=actions))
        changed.append((row.rule_id, row.number, found))
    return changed


def _disable_rules(bind: sa.Connection, steps: dict[Any, Why]) -> None:
    """Disable each enabled rule whose current version lost a condition in a step (`steps`) or
    writes a gone kind in a template, and say why."""
    rules = sa.table(
        "rules",
        sa.column("id"),
        sa.column("enabled", sa.Boolean()),
        sa.column("disabled_reason"),
        sa.column("disabled_reasons", types.json_type()),
    )
    enabled = {
        row.id for row in bind.execute(sa.select(rules.c.id).where(rules.c.enabled.is_(True)))
    }
    for rule, templates in list(current_templates(bind)):
        kind = _gone(templates)
        why = steps.get(rule) or (None if kind is None else (TEMPLATE_GONE, kind))
        if why is None or rule not in enabled:
            continue
        code, named = why
        bind.execute(
            rules.update()
            .where(rules.c.id == rule)
            .values(
                enabled=False,
                disabled_reason=REASON_TEXTS[code].format(kind=named),
                disabled_reasons=[{"code": code, "params": {"kind": named}}],
            )
        )


def _disable_webhooks(bind: sa.Connection) -> None:
    """Switch off each active webhook whose body (`template`) writes a gone kind, and say why."""
    webhooks = sa.table(
        "webhooks",
        sa.column("id"),
        sa.column("body"),
        sa.column("body_template"),
        sa.column("active", sa.Boolean()),
        sa.column("disabled_reason", types.json_type()),
    )
    query = sa.select(webhooks.c.id, webhooks.c.body_template).where(
        webhooks.c.active.is_(True),
        webhooks.c.body == "template",
        webhooks.c.body_template.is_not(None),
    )
    for id, template in bind.execute(query).all():
        kind = _gone([template])
        if kind is not None:
            bind.execute(
                webhooks.update()
                .where(webhooks.c.id == id)
                .values(
                    active=False, disabled_reason={"code": WEBHOOK_GONE, "params": {"kind": kind}}
                )
            )
