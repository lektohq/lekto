"""Signing in to a mailbox with OAuth

Revision ID: 0110
Revises: 0109
Create Date: 2026-12-26 00:00:00.000000

`mailboxes.oauth_...`: the client, its secret and the access given, null for every mailbox: each
signs in with its password.

SQLite adds the columns in place. The downgrade drops them and pauses the mailboxes that sign in
with OAuth: they have no password.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0110"
down_revision: str | None = "0109"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_mailboxes = sa.table(
    "mailboxes", sa.column("enabled", sa.Boolean()), sa.column("oauth_secret", sa.LargeBinary())
)


def upgrade() -> None:
    for column in (
        sa.Column("oauth_client", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True),
        sa.Column("oauth_secret", sa.LargeBinary(), nullable=True),
        sa.Column("oauth_refresh_token", sa.LargeBinary(), nullable=True),
        sa.Column("oauth_access_token", sa.LargeBinary(), nullable=True),
        sa.Column("oauth_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("oauth_granted_at", sa.DateTime(timezone=True), nullable=True),
    ):
        op.add_column("mailboxes", column)


def downgrade() -> None:
    op.execute(
        _mailboxes.update().where(_mailboxes.c.oauth_secret.is_not(None)).values(enabled=False)
    )
    # Dropped in place, not as a batch operation.
    for name in (
        "oauth_granted_at",
        "oauth_expires_at",
        "oauth_access_token",
        "oauth_refresh_token",
        "oauth_secret",
        "oauth_client",
    ):
        op.drop_column("mailboxes", name)
