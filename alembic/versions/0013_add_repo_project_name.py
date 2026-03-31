"""add repo project name

Revision ID: 0013_add_repo_project_name
Revises: 0012_add_user_auth_fields
Create Date: 2026-03-31
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0013_add_repo_project_name"
down_revision = "0012_add_user_auth_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """给仓库表增加项目名字段。"""
    op.add_column("repos", sa.Column("project_name", sa.String(length=255), nullable=True))
    op.create_index("ix_repos_project_name", "repos", ["project_name"], unique=False)


def downgrade() -> None:
    """回滚仓库项目名字段。"""
    op.drop_index("ix_repos_project_name", table_name="repos")
    op.drop_column("repos", "project_name")
