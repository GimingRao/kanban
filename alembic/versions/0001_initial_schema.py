"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-01-29

This consolidated migration combines all previous migrations (0001-0004) into a single
initial schema, as the project is not yet in production.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create departments table (first, due to self-referential FK)
    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("path", sa.String(length=512), nullable=False),
        sa.ForeignKeyConstraint(["parent_id"], ["departments.id"]),
    )
    op.create_index("ix_departments_path", "departments", ["path"])
    op.create_index("ix_departments_parent_id", "departments", ["parent_id"])

    # Create repos table
    op.create_table(
        "repos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_key", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("web_url", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("repo_key"),
    )

    # Create users table (references departments)
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("gitlab_user_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("department_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"]),
        sa.UniqueConstraint("gitlab_user_id", name="uq_users_gitlab_user_id"),
    )
    op.create_index("ix_users_gitlab_id", "users", ["gitlab_user_id"])
    op.create_index("ix_users_department_id", "users", ["department_id"])

    # Create commit_stats table (references repos and users)
    op.create_table(
        "commit_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("commit_sha", sa.String(length=64), nullable=False),
        sa.Column("committed_at", sa.DateTime(), nullable=False),
        sa.Column("additions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deletions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("files_changed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["repo_id"], ["repos.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint("commit_sha"),
    )
    op.create_index(
        "ix_commit_stats_repo_user_time",
        "commit_stats",
        ["repo_id", "user_id", "committed_at"],
    )

    # Create daily_stats table (references repos and users)
    op.create_table(
        "daily_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("added", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deleted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("commits_count", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["repo_id"], ["repos.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint("repo_id", "user_id", "day", name="uq_daily_repo_user_day"),
    )
    op.create_index(
        "ix_daily_stats_repo_user_day",
        "daily_stats",
        ["repo_id", "user_id", "day"],
    )

    # Create job_state table (references repos)
    op.create_table(
        "job_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.Integer(), nullable=False),
        sa.Column("branch", sa.String(length=255), nullable=False),
        sa.Column("last_commit_sha", sa.String(length=64), nullable=True),
        sa.Column("last_commit_time", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["repo_id"], ["repos.id"]),
        sa.UniqueConstraint("repo_id", "branch", name="uq_job_state_repo_branch"),
    )
    op.create_index(
        "ix_job_state_repo_branch",
        "job_state",
        ["repo_id", "branch"],
    )


def downgrade() -> None:
    op.drop_index("ix_job_state_repo_branch", table_name="job_state")
    op.drop_table("job_state")

    op.drop_index("ix_daily_stats_repo_user_day", table_name="daily_stats")
    op.drop_table("daily_stats")

    op.drop_index("ix_commit_stats_repo_user_time", table_name="commit_stats")
    op.drop_table("commit_stats")

    op.drop_index("ix_users_department_id", table_name="users")
    op.drop_index("ix_users_gitlab_id", table_name="users")
    op.drop_table("users")

    op.drop_table("repos")

    op.drop_index("ix_departments_parent_id", table_name="departments")
    op.drop_index("ix_departments_path", table_name="departments")
    op.drop_table("departments")
