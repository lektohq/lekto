"""Rules with the trigger `date`, the action `notify`, and reviews without yellow

Revision ID: 0102
Revises: 0101
Create Date: 2026-12-13 00:00:00.000000

A rule runs when a date of the document is reached, notifies people, and asks for a review
outside processing without making the document yellow (`.knowledge/plans/date-trigger.md`):

- `rule_versions.date`: the date the trigger `date` waits for; `rules.dates_since`: since when
  the rule waits for it. Null for every rule there is.
- `instance.rule_date_day`, `instance.rule_date_at`: the last run of the dates; none yet.
- `rule_date_marks`: the documents each rule ran on, by the day the date reached.
- `document_fields`: indexes on the dates of a field and on the ends of its periods, by which
  the run finds the documents.
- `documents.reviews`: the reviews rules ask for outside processing; null for every document.
- `push_preferences.notices`: what rules notified a person of; none for anyone. The kind `rule`
  (a rule notifies) is on for everyone who saved preferences with a kind on, as it is by
  default; whoever switched every kind off keeps none.

The upgrade changes no rule or document. The downgrade drops what it added and the kind `rule`;
a rule with the trigger `date` or the action `notify` is one the version before cannot read:
delete such rules before going back.
"""

from collections.abc import Callable, Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0102"
down_revision: str | None = "0101"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_RULE_KIND = "rule"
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
    # SQLite adds each column in place.
    op.add_column("rule_versions", sa.Column("date", types.json_type(), nullable=True))
    op.add_column("rules", sa.Column("dates_since", types.UtcDateTime(), nullable=True))
    op.add_column("instance", sa.Column("rule_date_day", sa.Date(), nullable=True))
    op.add_column("instance", sa.Column("rule_date_at", types.UtcDateTime(), nullable=True))
    op.add_column("documents", sa.Column("reviews", types.json_type(), nullable=True))
    op.add_column(
        "push_preferences",
        sa.Column("notices", types.json_type(), nullable=False, server_default="[]"),
    )
    _kinds(lambda kinds: sorted({*kinds, _RULE_KIND}) if kinds else kinds)
    op.create_table(
        "rule_date_marks",
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("pending", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["rule_id"],
            ["rules.id"],
            name=op.f("fk_rule_date_marks_rule_id_rules"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_rule_date_marks_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("rule_id", "document_id", "day", name=op.f("pk_rule_date_marks")),
    )
    op.create_index(
        op.f("ix_rule_date_marks_document_id"), "rule_date_marks", ["document_id"], unique=False
    )
    op.create_index(op.f("ix_rule_date_marks_day"), "rule_date_marks", ["day"], unique=False)
    op.create_index(
        op.f("ix_document_fields_field_id_value_date"),
        "document_fields",
        ["field_id", "value_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_document_fields_field_id_value_date_end"),
        "document_fields",
        ["field_id", "value_date_end"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_document_fields_field_id_value_date_end"), table_name="document_fields")
    op.drop_index(op.f("ix_document_fields_field_id_value_date"), table_name="document_fields")
    op.drop_index(op.f("ix_rule_date_marks_day"), table_name="rule_date_marks")
    op.drop_index(op.f("ix_rule_date_marks_document_id"), table_name="rule_date_marks")
    op.drop_table("rule_date_marks")
    _kinds(lambda kinds: [kind for kind in kinds if kind != _RULE_KIND])
    # Dropped in place, not as batch operations.
    op.drop_column("push_preferences", "notices")
    op.drop_column("documents", "reviews")
    op.drop_column("instance", "rule_date_at")
    op.drop_column("instance", "rule_date_day")
    op.drop_column("rules", "dates_since")
    op.drop_column("rule_versions", "date")
