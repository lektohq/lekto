"""The marks of the dates stay for good, and `document.date_reached` gets its own

Revision ID: 0103
Revises: 0102
Create Date: 2026-12-14 00:00:00.000000

A rule with the trigger `date` runs on a document once per day reached, for good
(`.knowledge/plans/date-trigger.md`): its marks (`rule_date_marks`) no longer go after the
window of the daily run, but with their rule or their document. The upgrade forgets the marks
of the rules that are deleted already and drops the index on the day, by which they went.

`date_event_marks`: what `document.date_reached` went out for, by document, date and day, so
the daily run sends one event each while its window takes in the day of the run before; none
yet.

The downgrade drops `date_event_marks` and puts the index back; the marks of deleted rules do
not come back.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0103"
down_revision: str | None = "0102"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_rules = sa.table("rules", sa.column("id", sa.Uuid()), sa.column("deleted_at"))
_marks = sa.table("rule_date_marks", sa.column("rule_id", sa.Uuid()))


def upgrade() -> None:
    op.execute(
        sa.delete(_marks).where(
            _marks.c.rule_id.in_(sa.select(_rules.c.id).where(_rules.c.deleted_at.is_not(None)))
        )
    )
    op.drop_index(op.f("ix_rule_date_marks_day"), table_name="rule_date_marks")
    op.create_table(
        "date_event_marks",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_date_event_marks_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("document_id", "source", "day", name=op.f("pk_date_event_marks")),
    )
    op.create_index(op.f("ix_date_event_marks_day"), "date_event_marks", ["day"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_date_event_marks_day"), table_name="date_event_marks")
    op.drop_table("date_event_marks")
    op.create_index(op.f("ix_rule_date_marks_day"), "rule_date_marks", ["day"], unique=False)
