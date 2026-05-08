"""add is_deleted/deleted_at to commit_stats and create commit_deletion_logs

Revision ID: 0022_add_commit_deletion
Revises: 0021_add_skill_timestamps
Create Date: 2026-05-07
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0022_add_commit_deletion"
down_revision = "0021_add_skill_timestamps"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "commit_stats",
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "commit_stats",
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_commit_stats_is_deleted", "commit_stats", ["is_deleted"])

    op.create_table(
        "commit_deletion_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("submission_id", sa.String(64), nullable=False),
        sa.Column("admin_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("admin_name", sa.String(255), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("commit_ids_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("submission_id"),
    )
    op.create_index("ix_deletion_logs_admin_user_id", "commit_deletion_logs", ["admin_user_id"])
    op.create_index("ix_deletion_logs_created_at", "commit_deletion_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_deletion_logs_created_at", table_name="commit_deletion_logs")
    op.drop_index("ix_deletion_logs_admin_user_id", table_name="commit_deletion_logs")
    op.drop_table("commit_deletion_logs")

    op.drop_index("ix_commit_stats_is_deleted", table_name="commit_stats")
    op.drop_column("commit_stats", "deleted_at")
    op.drop_column("commit_stats", "is_deleted")
