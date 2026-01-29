"""remove repo_id from users table

Revision ID: 0003_remove_user_repo_id
Revises: 0002_add_departments
Create Date: 2026-01-28
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_remove_user_repo_id"
down_revision = "0002_add_departments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("users_repo_id_fkey", "users", type_="foreignkey")
    op.drop_index("ix_users_repo_gitlab", table_name="users")
    op.drop_column("users", "repo_id")
    op.create_unique_constraint("uq_users_gitlab_user_id", "users", ["gitlab_user_id"])
    op.create_index("ix_users_gitlab_id", "users", ["gitlab_user_id"])


def downgrade() -> None:
    op.drop_index("ix_users_gitlab_id", table_name="users")
    op.drop_constraint("uq_users_gitlab_user_id", "users", type_="unique")
    op.add_column("users", sa.Column("repo_id", sa.Integer(), nullable=False))
    op.create_foreign_key("users_repo_id_fkey", "users", "repos", ["repo_id"], ["id"])
    op.create_index("ix_users_repo_gitlab", "users", ["repo_id", "gitlab_user_id"])
