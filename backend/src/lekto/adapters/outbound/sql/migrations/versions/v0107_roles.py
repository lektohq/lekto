"""Roles with rights beside admin and user, and the rights of roles in stored rights

Revision ID: 0107
Revises: 0106
Create Date: 2026-12-18 00:00:00.000000

`roles`: the roles an admin makes, a name unique regardless of case and the rights of roles
they give (`manage:…`); `user_roles`: who has which. None is made: every user keeps what they
may, an admin everything.

The rights stored with an API token, a bulk operation and a rule application (none: every right
of the user) change so that each may what it may now: `admin:mailboxes` becomes
`manage:intake` (which may change the intake too), `admin:private_webhooks` becomes
`manage:private_webhooks`, and one with `admin:manage` gets every other right of a role
besides, for what `admin:manage` opened before (master data, the intake, the runs of the
system); a webhook to an address that is not public stays with `admin:private_webhooks` alone.

The downgrade takes the rights of roles out again: `manage:intake` becomes `admin:mailboxes`,
`manage:private_webhooks` `admin:private_webhooks`, the others go; it drops both tables.
"""

import json
from collections.abc import Callable, Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0107"
down_revision: str | None = "0106"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The rights of roles as of this revision.
_ROLE_RIGHTS = [
    "manage:contacts",
    "manage:contacts_create",
    "manage:document_types",
    "manage:document_types_create",
    "manage:fields",
    "manage:fields_create",
    "manage:intake",
    "manage:private_webhooks",
    "manage:system",
    "manage:tags",
    "manage:tags_create",
]
_RENAMED = {
    "admin:mailboxes": "manage:intake",
    "admin:private_webhooks": "manage:private_webhooks",
}
# What `admin:manage` opened before: every right of a role but the one of its own.
_MANAGED = set(_ROLE_RIGHTS) - {"manage:private_webhooks"}
_TABLES = ("api_tokens", "bulk_operations", "rule_applications")


def _upgraded(rights: list[str]) -> list[str]:
    new = {_RENAMED.get(right, right) for right in rights}
    if "admin:manage" in new:
        new |= _MANAGED
    return sorted(new)


def _downgraded(rights: list[str]) -> list[str]:
    back = {name: right for right, name in _RENAMED.items()}
    kept = [right for right in rights if right in back or not right.startswith("manage:")]
    return sorted({back.get(right, right) for right in kept})


def _rewrite(change: Callable[[list[str]], list[str]]) -> None:
    connection = op.get_bind()
    for name in _TABLES:
        table = sa.table(name, sa.column("id", sa.Uuid()), sa.column("rights", types.json_type()))
        for id, rights in connection.execute(sa.select(table.c.id, table.c.rights)).all():
            stored = json.loads(rights) if isinstance(rights, str) else rights
            if stored is None:
                continue
            new = change(list(stored))
            if new != sorted(stored):
                connection.execute(table.update().where(table.c.id == id).values(rights=new))


def upgrade() -> None:
    op.create_table(
        "roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("name_key", sa.Text(), nullable=False),
        sa.Column("rights", types.json_type(), nullable=False),
        sa.Column("created_at", types.UtcDateTime(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("name_key", name=op.f("uq_roles_name_key")),
    )
    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_roles_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_user_roles_role_id_roles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "role_id", name=op.f("pk_user_roles")),
    )
    op.create_index(op.f("ix_user_roles_role_id"), "user_roles", ["role_id"], unique=False)
    _rewrite(_upgraded)


def downgrade() -> None:
    _rewrite(_downgraded)
    op.drop_index(op.f("ix_user_roles_role_id"), table_name="user_roles")
    op.drop_table("user_roles")
    op.drop_table("roles")
