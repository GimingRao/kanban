"""add commit_file_diffs table

Revision ID: 0023_add_commit_file_diffs
Revises: 0022_add_commit_deletion
Create Date: 2026-05-14
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0023_add_commit_file_diffs"
down_revision = "0022_add_commit_deletion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "commit_file_diffs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("commit_id", sa.Integer(), sa.ForeignKey("commit_stats.id"), nullable=False),
        sa.Column("file_path", sa.String(1024), nullable=False),
        sa.Column("added_lines_json", sa.Text(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("ai_line_positions_json", sa.Text(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("added_line_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("ai_line_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("commit_id", "file_path", name="uq_commit_file_diffs_commit_id_file_path"),
    )
    op.create_index("ix_commit_file_diffs_commit_id", "commit_file_diffs", ["commit_id"])
    op.create_index("ix_commit_file_diffs_created_at", "commit_file_diffs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_commit_file_diffs_created_at", table_name="commit_file_diffs")
    op.drop_index("ix_commit_file_diffs_commit_id", table_name="commit_file_diffs")
    op.drop_table("commit_file_diffs")
