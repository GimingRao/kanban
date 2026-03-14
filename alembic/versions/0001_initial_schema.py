"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-01-29

项目尚未上线，初始迁移直接创建当前最终结构。
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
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

    op.create_table(
        "repos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_key", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("web_url", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("repo_key"),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("git_name", sa.String(length=255), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("department_id", sa.Integer(), nullable=True),
        sa.Column("worker_id", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"]),
        sa.UniqueConstraint("worker_id", name="uq_users_worker_id"),
    )
    op.create_index("ix_users_git_name", "users", ["git_name"])
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_department_id", "users", ["department_id"])

    op.create_table(
        "commit_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("commit_url", sa.String(length=1024), nullable=False),
        sa.Column("patch_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("committed_at", sa.DateTime(), nullable=False),
        sa.Column("additions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("files_changed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("ai_generated_lines", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["repo_id"], ["repos.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint("commit_url"),
        sa.UniqueConstraint("repo_id", "patch_fingerprint", name="uq_commit_stats_repo_patch_fingerprint"),
    )
    op.create_index("ix_commit_stats_repo_user_time", "commit_stats", ["repo_id", "user_id", "committed_at"])

    op.create_table(
        "daily_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("added", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("commits_count", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["repo_id"], ["repos.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint("repo_id", "user_id", "day", name="uq_daily_repo_user_day"),
    )
    op.create_index("ix_daily_stats_repo_user_day", "daily_stats", ["repo_id", "user_id", "day"])

    op.create_table(
        "job_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repo_id", sa.Integer(), nullable=False),
        sa.Column("branch", sa.String(length=255), nullable=False),
        sa.Column("last_commit_url", sa.String(length=1024), nullable=True),
        sa.Column("last_commit_time", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["repo_id"], ["repos.id"]),
        sa.UniqueConstraint("repo_id", "branch", name="uq_job_state_repo_branch"),
    )
    op.create_index("ix_job_state_repo_branch", "job_state", ["repo_id", "branch"])

    op.create_table(
        "ai_code_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("worker_id", sa.String(length=255), nullable=False),
        sa.Column("ai_tool", sa.String(length=50), nullable=False),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.Column("repo_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("diff_content", sa.Text(), nullable=False),
        sa.Column("lines_added_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["repo_id"], ["repos.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint("event_id", name="uq_ai_code_records_event_id"),
    )
    op.create_index("ix_ai_code_records_event_id", "ai_code_records", ["event_id"], unique=True)
    op.create_index("ix_ai_code_records_worker_id", "ai_code_records", ["worker_id"])
    op.create_index("ix_ai_code_records_timestamp", "ai_code_records", ["timestamp"])
    op.create_index("ix_ai_code_records_repo_id", "ai_code_records", ["repo_id"])
    op.create_index("ix_ai_code_records_user_id", "ai_code_records", ["user_id"])

    op.create_table(
        "ai_code_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("record_id", sa.Integer(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("line_content", sa.Text(), nullable=False),
        sa.Column("line_content_normalized", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["record_id"], ["ai_code_records.id"]),
    )
    op.create_index("ix_ai_code_lines_record_line", "ai_code_lines", ["record_id", "line_number"])
    op.create_index("ix_ai_code_lines_normalized", "ai_code_lines", ["line_content_normalized"])


def downgrade() -> None:
    op.drop_index("ix_ai_code_lines_normalized", table_name="ai_code_lines")
    op.drop_index("ix_ai_code_lines_record_line", table_name="ai_code_lines")
    op.drop_table("ai_code_lines")

    op.drop_index("ix_ai_code_records_user_id", table_name="ai_code_records")
    op.drop_index("ix_ai_code_records_repo_id", table_name="ai_code_records")
    op.drop_index("ix_ai_code_records_timestamp", table_name="ai_code_records")
    op.drop_index("ix_ai_code_records_worker_id", table_name="ai_code_records")
    op.drop_index("ix_ai_code_records_event_id", table_name="ai_code_records")
    op.drop_table("ai_code_records")

    op.drop_index("ix_job_state_repo_branch", table_name="job_state")
    op.drop_table("job_state")

    op.drop_index("ix_daily_stats_repo_user_day", table_name="daily_stats")
    op.drop_table("daily_stats")

    op.drop_index("ix_commit_stats_repo_user_time", table_name="commit_stats")
    op.drop_table("commit_stats")

    op.drop_index("ix_users_department_id", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_index("ix_users_git_name", table_name="users")
    op.drop_table("users")

    op.drop_table("repos")

    op.drop_index("ix_departments_parent_id", table_name="departments")
    op.drop_index("ix_departments_path", table_name="departments")
    op.drop_table("departments")
