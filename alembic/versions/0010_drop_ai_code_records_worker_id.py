"""删除 ai_code_records.worker_id 列。

Revision ID: 0010_drop_ai_code_records_worker_id
Revises: 0009_ai_code_repo_id
Create Date: 2026-03-19
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0010_drop_ai_code_records_worker_id"
down_revision = "0009_ai_code_repo_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """删除 ai_code_records 表中的 worker_id 字段及其索引。"""
    with op.batch_alter_table("ai_code_records") as batch_op:
        batch_op.drop_index("ix_ai_code_records_worker_id")
        batch_op.drop_column("worker_id")


def downgrade() -> None:
    """回滚时恢复 worker_id 字段和索引，但历史值无法自动恢复。"""
    with op.batch_alter_table("ai_code_records") as batch_op:
        batch_op.add_column(sa.Column("worker_id", sa.String(length=255), nullable=True))
        batch_op.create_index("ix_ai_code_records_worker_id", ["worker_id"], unique=False)
