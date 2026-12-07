"""What the automation read for a custom field, what the person kept and the model's quote

Revision ID: 0091
Revises: 0090
Create Date: 2026-12-07 18:00:00.000000

`field_verdicts.value_read`, `value_kept` (JSON) and `quote`: kept with each verdict on a custom
field from now on, for the field's values in its editor
(`.knowledge/decisions/2026-12-07-field-values-tab.md`). Verdicts made before have none; the
downgrade drops them.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0091"
down_revision: str | None = "0090"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("field_verdicts", sa.Column("value_read", types.json_type(), nullable=True))
    op.add_column("field_verdicts", sa.Column("value_kept", types.json_type(), nullable=True))
    op.add_column("field_verdicts", sa.Column("quote", sa.Text(), nullable=True))


def downgrade() -> None:
    # Dropped in place, not as a batch operation.
    for column in ("quote", "value_kept", "value_read"):
        op.drop_column("field_verdicts", column)
