"""将 AI 代码记录的仓库关联从 repo_id 切换为 repo_name。

Revision ID: 0008_ai_code_records_use_repo_name
Revises: 0007_add_mcp_services
Create Date: 2026-03-16
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0008_ai_code_records_use_repo_name"
down_revision = "0007_add_mcp_services"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """将 ai_code_records 表从 repo_id 外键迁移到 repo_name 文本字段。"""
    op.add_column(
        "ai_code_records",
        sa.Column("repo_name", sa.String(length=255), nullable=True),
    )

    # 使用历史 repo_id 关联 repos.name，尽量把已有记录回填为原始仓库名。
    ai_code_records = sa.table(
        "ai_code_records",
        sa.column("repo_id", sa.Integer()),
        sa.column("repo_name", sa.String(length=255)),
    )
    repos = sa.table(
        "repos",
        sa.column("id", sa.Integer()),
        sa.column("name", sa.String(length=255)),
    )
    op.execute(
        ai_code_records.update()
        .where(ai_code_records.c.repo_id.is_not(None))
        .values(
            repo_name=sa.select(repos.c.name)
            .where(repos.c.id == ai_code_records.c.repo_id)
            .scalar_subquery()
        )
    )

    with op.batch_alter_table("ai_code_records") as batch_op:
        batch_op.drop_index("ix_ai_code_records_repo_id")
        batch_op.create_index("ix_ai_code_records_repo_name", ["repo_name"], unique=False)
        batch_op.drop_column("repo_id")


def downgrade() -> None:
    """将 ai_code_records 表从 repo_name 文本字段回退为 repo_id 外键字段。"""
    with op.batch_alter_table("ai_code_records") as batch_op:
        batch_op.add_column(sa.Column("repo_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(None, "repos", ["repo_id"], ["id"])
        batch_op.create_index("ix_ai_code_records_repo_id", ["repo_id"], unique=False)
        batch_op.drop_index("ix_ai_code_records_repo_name")

    # 回退时按 repos.name 做最佳努力回填；若存在同名仓库则无法保证唯一性。
    ai_code_records = sa.table(
        "ai_code_records",
        sa.column("repo_id", sa.Integer()),
        sa.column("repo_name", sa.String(length=255)),
    )
    repos = sa.table(
        "repos",
        sa.column("id", sa.Integer()),
        sa.column("name", sa.String(length=255)),
    )
    op.execute(
        ai_code_records.update()
        .where(ai_code_records.c.repo_name.is_not(None))
        .values(
            repo_id=sa.select(repos.c.id)
            .where(sa.func.lower(repos.c.name) == sa.func.lower(ai_code_records.c.repo_name))
            .limit(1)
            .scalar_subquery()
        )
    )

    with op.batch_alter_table("ai_code_records") as batch_op:
        batch_op.drop_column("repo_name")
