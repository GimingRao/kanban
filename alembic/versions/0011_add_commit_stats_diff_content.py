"""为 commit_stats 增加 diff_content 字段。

Revision ID: 0011_add_commit_stats_diff_content
Revises: 0010_drop_ai_code_records_worker_id
Create Date: 2026-03-19
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0011_add_commit_stats_diff_content"
down_revision = "0010_drop_ai_code_records_worker_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """为 commit_stats 增加用于历史重算的 diff_content 字段。"""
    with op.batch_alter_table("commit_stats") as batch_op:
        batch_op.add_column(
            sa.Column(
                "diff_content",
                sa.Text(),
                nullable=False,
                server_default="",
            )
        )


def downgrade() -> None:
    """回滚时删除 commit_stats.diff_content 字段。"""
    with op.batch_alter_table("commit_stats") as batch_op:
        batch_op.drop_column("diff_content")
