"""add user is_agent flag

Revision ID: 0025_add_user_is_agent
Revises: 0024_ai_dedup
Create Date: 2026-07-07
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0025_add_user_is_agent"
down_revision = "0024_ai_dedup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """为 users 表新增 is_agent 标志，用于 AI 代码占比白名单。"""
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column(
                "is_agent",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )


def downgrade() -> None:
    """回滚 users 表的 is_agent 字段。"""
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("is_agent")
