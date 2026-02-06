"""remove deleted fields for add-only metrics

Revision ID: 0004_remove_deleted_fields
Revises: 0003_add_ai_code_lines
Create Date: 2026-02-06
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0004_remove_deleted_fields"
down_revision = "0003_add_ai_code_lines"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("commit_stats", "deletions")
    op.drop_column("daily_stats", "deleted")


def downgrade() -> None:
    op.add_column(
        "daily_stats",
        sa.Column("deleted", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "commit_stats",
        sa.Column("deletions", sa.Integer(), nullable=False, server_default="0"),
    )
