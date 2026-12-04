"""Whether a run may read pages with the vision language model as the setting says

Revision ID: 0089
Revises: 0088
Create Date: 2026-12-04 15:00:00.000000

The vision language model reads pages without being asked where `LEKTO_VLM_READ` says so (Tobi,
04.12.2026; `.knowledge/decisions/2026-12-04-vlm-read-and-page-images.md`), but never in a
migration: `documents.processing_vision_by_setting` says whether the current run may. It may in
every run after the upgrade but that of a migrated document; the downgrade drops it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0089"
down_revision: str | None = "0088"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column(
            "processing_vision_by_setting", sa.Boolean(), server_default=sa.true(), nullable=False
        ),
    )
    documents = sa.table(
        "documents",
        sa.column("channel", sa.Text()),
        sa.column("processing_vision_by_setting", sa.Boolean()),
    )
    op.execute(
        documents.update()
        .where(documents.c.channel == "migration")
        .values(processing_vision_by_setting=False)
    )


def downgrade() -> None:
    # Not a batch operation: on SQLite, it would copy the table.
    op.drop_column("documents", "processing_vision_by_setting")
