"""Intake folders: folders Lekto reads files from, with their rules, records and sightings

Revision ID: 0093
Revises: 0092
Create Date: 2026-12-09 18:00:00.000000

`intake_folders` (names unique regardless of case, the fallback person kept), `folder_rules`,
`folder_records` and `folder_sightings` go with their folder; `folder_origins` go with their
document and stay when the folder goes. Nobody has a folder after the update. The downgrade
drops all five.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from lekto.adapters.outbound.sql import types

revision: str = "0093"
down_revision: str | None = "0092"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "intake_folders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("name_key", sa.Text(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("recursive", sa.Boolean(), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("fallback", sa.Text(), nullable=False),
        sa.Column("fallback_user_id", sa.Uuid(), nullable=True),
        sa.Column("after", sa.Text(), nullable=False),
        sa.Column("move_to", sa.Text(), nullable=False),
        sa.Column("failed_to", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_attempt_at", types.UtcDateTime(), nullable=True),
        sa.Column("last_success_at", types.UtcDateTime(), nullable=True),
        sa.Column("error", types.json_type(), nullable=True),
        sa.Column("files", sa.Integer(), nullable=False),
        sa.Column("documents", sa.Integer(), nullable=False),
        sa.Column("file_failed_at", types.UtcDateTime(), nullable=True),
        sa.Column("file_failed", types.json_type(), nullable=True),
        sa.Column("created_at", types.UtcDateTime(), nullable=False),
        sa.Column("updated_at", types.UtcDateTime(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["fallback_user_id"],
            ["users.id"],
            name=op.f("fk_intake_folders_fallback_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_intake_folders")),
        sa.UniqueConstraint("name_key", name=op.f("uq_intake_folders_name_key")),
    )
    op.create_table(
        "folder_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("folder_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("conditions", types.json_type(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("disabled_reason", types.json_type(), nullable=True),
        sa.Column("created_at", types.UtcDateTime(), nullable=False),
        sa.Column("updated_at", types.UtcDateTime(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["folder_id"],
            ["intake_folders.id"],
            name=op.f("fk_folder_rules_folder_id_intake_folders"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_folder_rules")),
    )
    op.create_index(op.f("ix_folder_rules_folder_id"), "folder_rules", ["folder_id"])
    op.create_table(
        "folder_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("folder_id", sa.Uuid(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("modified_at", types.UtcDateTime(), nullable=False),
        sa.Column("file_type", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason", types.json_type(), nullable=True),
        sa.Column("rule", sa.Text(), nullable=True),
        sa.Column("rule_id", sa.Uuid(), nullable=True),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("read_at", types.UtcDateTime(), nullable=False),
        sa.Column("decided_at", types.UtcDateTime(), nullable=True),
        sa.Column("after", sa.Text(), nullable=True),
        sa.Column("moved_to", sa.Text(), nullable=True),
        sa.Column("gone_at", types.UtcDateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["folder_id"],
            ["intake_folders.id"],
            name=op.f("fk_folder_records_folder_id_intake_folders"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_folder_records")),
    )
    op.create_index(
        op.f("ix_folder_records_folder_id_read_at"), "folder_records", ["folder_id", "read_at"]
    )
    op.create_table(
        "folder_sightings",
        sa.Column("folder_id", sa.Uuid(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("modified_at", types.UtcDateTime(), nullable=False),
        sa.Column("seen_at", types.UtcDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["folder_id"],
            ["intake_folders.id"],
            name=op.f("fk_folder_sightings_folder_id_intake_folders"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("folder_id", "path", name=op.f("pk_folder_sightings")),
    )
    op.create_table(
        "folder_origins",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("record_id", sa.Uuid(), nullable=False),
        sa.Column("folder_id", sa.Uuid(), nullable=False),
        sa.Column("folder", sa.Text(), nullable=False),
        sa.Column("rule", sa.Text(), nullable=True),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("read_at", types.UtcDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_folder_origins_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("document_id", name=op.f("pk_folder_origins")),
    )


def downgrade() -> None:
    op.drop_table("folder_origins")
    op.drop_table("folder_sightings")
    op.drop_table("folder_records")
    op.drop_table("folder_rules")
    op.drop_table("intake_folders")
