"""将 AI 代码记录的仓库字段从 repo_name 切换为 repo_id。

Revision ID: 0009_ai_code_repo_id
Revises: 0008_ai_code_repo_name
Create Date: 2026-03-18
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0009_ai_code_repo_id"
down_revision = "0008_ai_code_repo_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """将 ai_code_records 表从 repo_name 文本字段迁移为 repo_id 外键字段。"""
    with op.batch_alter_table("ai_code_records") as batch_op:
        batch_op.add_column(sa.Column("repo_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_ai_code_records_repo_id_repos", "repos", ["repo_id"], ["id"])

    ai_code_records = sa.table(
        "ai_code_records",
        sa.column("repo_name", sa.String(length=255)),
        sa.column("repo_id", sa.Integer()),
    )
    repos = sa.table(
        "repos",
        sa.column("id", sa.Integer()),
        sa.column("name", sa.String(length=255)),
        sa.column("repo_key", sa.String(length=255)),
    )

    # 按历史 repo_name 尽力回填 repo_id，兼容旧数据升级。
    op.execute(
        ai_code_records.update()
        .where(ai_code_records.c.repo_name.is_not(None))
        .values(
            repo_id=sa.select(repos.c.id)
            .where(
                sa.or_(
                    sa.func.lower(repos.c.name) == sa.func.lower(ai_code_records.c.repo_name),
                    sa.func.lower(repos.c.repo_key) == sa.func.lower(ai_code_records.c.repo_name),
                )
            )
            .limit(1)
            .scalar_subquery()
        )
    )

    with op.batch_alter_table("ai_code_records") as batch_op:
        batch_op.create_index("ix_ai_code_records_repo_id", ["repo_id"], unique=False)
        batch_op.drop_index("ix_ai_code_records_repo_name")
        batch_op.drop_column("repo_name")


def downgrade() -> None:
    """将 ai_code_records 表从 repo_id 外键字段回退为 repo_name 文本字段。"""
    with op.batch_alter_table("ai_code_records") as batch_op:
        batch_op.add_column(sa.Column("repo_name", sa.String(length=255), nullable=True))
        batch_op.create_index("ix_ai_code_records_repo_name", ["repo_name"], unique=False)
        batch_op.drop_index("ix_ai_code_records_repo_id")

    ai_code_records = sa.table(
        "ai_code_records",
        sa.column("repo_name", sa.String(length=255)),
        sa.column("repo_id", sa.Integer()),
    )
    repos = sa.table(
        "repos",
        sa.column("id", sa.Integer()),
        sa.column("name", sa.String(length=255)),
        sa.column("repo_key", sa.String(length=255)),
    )

    # 回退时优先使用 repo_key，兼容当前 URL 驱动的 repo 定义。
    op.execute(
        ai_code_records.update()
        .where(ai_code_records.c.repo_id.is_not(None))
        .values(
            repo_name=sa.select(sa.func.coalesce(repos.c.repo_key, repos.c.name))
            .where(repos.c.id == ai_code_records.c.repo_id)
            .limit(1)
            .scalar_subquery()
        )
    )

    with op.batch_alter_table("ai_code_records") as batch_op:
        batch_op.drop_constraint("fk_ai_code_records_repo_id_repos", type_="foreignkey")
        batch_op.drop_column("repo_id")
