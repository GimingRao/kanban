"""更新 skills 表名称约束、下载次数，并放宽 skill_md_content 非空限制。

Revision ID: 0016_skill_download_name
Revises: 0015_expand_skills_schema
Create Date: 2026-04-08
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0016_skill_download_name"
down_revision = "0015_expand_skills_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """为 skills 表增加唯一名称和下载次数，并允许 skill_md_content 为空。"""
    op.add_column("skills", sa.Column("download_count", sa.Integer(), nullable=False, server_default="0"))
    op.alter_column("skills", "download_count", server_default=None)
    op.alter_column(
        "skills",
        "skill_md_content",
        existing_type=sa.Text(),
        nullable=True,
    )
    op.drop_index("ix_skills_name", table_name="skills")
    op.create_index("ix_skills_name", "skills", ["name"], unique=True)


def downgrade() -> None:
    """回滚 skills 表的名称约束、下载次数和 skill_md_content 空值设置。"""
    op.drop_index("ix_skills_name", table_name="skills")
    op.create_index("ix_skills_name", "skills", ["name"], unique=False)
    op.alter_column(
        "skills",
        "skill_md_content",
        existing_type=sa.Text(),
        nullable=False,
        existing_server_default=None,
    )
    op.drop_column("skills", "download_count")
