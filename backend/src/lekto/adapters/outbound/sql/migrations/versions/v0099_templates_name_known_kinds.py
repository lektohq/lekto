"""Templates name the kinds of facts Lekto knows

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

An enabled rule whose current version writes a gone kind in a template (`facts.vat_id`) is
disabled and says why; the template stays. So is the rule of a title pattern that writes one: it
is on again once the type's pattern names nothing Lekto does not know. A rule disabled before or
deleted keeps its state and its reason. A webhook's body that writes a gone kind stays as it is.

The downgrade changes nothing: what is gone stays gone.
"""

from collections.abc import Sequence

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
REASON = "rule_template_fact_kind_gone"
REASON_TEXT = "a template writes '{kind}', a kind of number Lekto no longer knows"


def upgrade() -> None:
    bind = op.get_bind()
    rewrite_templates(bind, _renamed)
    _disable_rules(bind)


def downgrade() -> None:
    pass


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


def _disable_rules(bind: sa.Connection) -> None:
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
        if kind is None or rule not in enabled:
            continue
        bind.execute(
            rules.update()
            .where(rules.c.id == rule)
            .values(
                enabled=False,
                disabled_reason=REASON_TEXT.format(kind=kind),
                disabled_reasons=[{"code": REASON, "params": {"kind": kind}}],
            )
        )
