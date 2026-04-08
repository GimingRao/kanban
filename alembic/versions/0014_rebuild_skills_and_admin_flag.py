"""重建精简版 skills 表，并补充 users.is_admin 字段。

Revision ID: 0014_skills_and_admin_flag
Revises: 0013_add_repo_project_name
Create Date: 2026-04-07
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0014_skills_and_admin_flag"
down_revision = "0013_add_repo_project_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """创建精简版 skills 表，并为 users 表增加管理员标记。"""
    op.create_table(
        "skills",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False, server_default=""),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_skills_name", "skills", ["name"], unique=False)
    op.create_index("ix_skills_user_id", "skills", ["user_id"], unique=False)
    op.create_index("ix_skills_updated_at", "skills", ["updated_at"], unique=False)

    op.add_column(
        "users",
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    """回滚精简版 skills 表和 users.is_admin 字段。"""
    op.drop_column("users", "is_admin")

    op.drop_index("ix_skills_updated_at", table_name="skills")
    op.drop_index("ix_skills_user_id", table_name="skills")
    op.drop_index("ix_skills_name", table_name="skills")
    op.drop_table("skills")
