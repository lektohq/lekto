"""The configuration the worker kept when it last started

Revision ID: 0092
Revises: 0091
Create Date: 2026-12-07 22:00:00.000000

`instance.worker_configuration` (JSON) and `worker_configuration_at`: each setting of the worker,
secrets only as set or not, for the page of the settings beside the API's
(`.knowledge/decisions/2026-12-07-settings-page.md`). Empty until a worker starts.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0092"
down_revision: str | None = "0091"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("instance", sa.Column("worker_configuration", types.json_type(), nullable=True))
    op.add_column(
        "instance", sa.Column("worker_configuration_at", types.UtcDateTime(), nullable=True)
    )


def downgrade() -> None:
    # Dropped in place, not as a batch operation.
    for column in ("worker_configuration_at", "worker_configuration"):
        op.drop_column("instance", column)
