"""add AI code dedup fingerprint

Revision ID: 0024_ai_dedup
Revises: 0023_add_commit_file_diffs
Create Date: 2026-05-15
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0024_ai_dedup"
down_revision = "0023_add_commit_file_diffs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """为 AI 记录新增内容去重指纹字段和时间范围查询索引。"""
    op.add_column(
        "ai_code_records",
        sa.Column("dedup_fingerprint", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_ai_code_records_dedup_time",
        "ai_code_records",
        ["dedup_fingerprint", "timestamp"],
    )


def downgrade() -> None:
    """回滚 AI 记录内容去重指纹字段和索引。"""
    op.drop_index("ix_ai_code_records_dedup_time", table_name="ai_code_records")
    op.drop_column("ai_code_records", "dedup_fingerprint")
