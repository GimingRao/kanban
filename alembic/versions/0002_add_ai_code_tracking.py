"""add AI code tracking

Revision ID: 0002_add_ai_code_tracking
Revises: 0001_initial_schema
Create Date: 2026-01-31

This migration adds:
1. worker_id column to users table
2. ai_generated_lines column to commit_stats table
3. ai_code_records table for tracking AI-generated code
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0002_add_ai_code_tracking"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Task 1.1: Add worker_id column to users table
    op.add_column(
        "users",
        sa.Column("worker_id", sa.String(length=255), nullable=True)
    )
    op.create_unique_constraint("uq_users_worker_id", "users", ["worker_id"])

    # Task 1.2: Add ai_generated_lines column to commit_stats table
    op.add_column(
        "commit_stats",
        sa.Column(
            "ai_generated_lines",
            sa.Integer(),
            nullable=False,
            server_default="0"
        )
    )

    # Task 1.3: Create ai_code_records table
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
        sa.Column("lines_added_total", sa.Integer(), server_default="0"),
        sa.Column("status", sa.String(length=20), server_default="pending"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["repo_id"], ["repos.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint("event_id", name="uq_ai_code_records_event_id"),
    )

    # Create index for ai_code_records
    op.create_index(
        "ix_ai_code_records_event_id",
        "ai_code_records",
        ["event_id"],
        unique=True
    )
    op.create_index(
        "ix_ai_code_records_worker_id",
        "ai_code_records",
        ["worker_id"]
    )
    op.create_index(
        "ix_ai_code_records_timestamp",
        "ai_code_records",
        ["timestamp"]
    )
    op.create_index(
        "ix_ai_code_records_repo_id",
        "ai_code_records",
        ["repo_id"]
    )
    op.create_index(
        "ix_ai_code_records_user_id",
        "ai_code_records",
        ["user_id"]
    )


def downgrade() -> None:
    # Task 1.3: Drop ai_code_records table
    op.drop_index("ix_ai_code_records_user_id", table_name="ai_code_records")
    op.drop_index("ix_ai_code_records_repo_id", table_name="ai_code_records")
    op.drop_index("ix_ai_code_records_timestamp", table_name="ai_code_records")
    op.drop_index("ix_ai_code_records_worker_id", table_name="ai_code_records")
    op.drop_index("ix_ai_code_records_event_id", table_name="ai_code_records")
    op.drop_table("ai_code_records")

    # Task 1.2: Remove ai_generated_lines column from commit_stats table
    op.drop_column("commit_stats", "ai_generated_lines")

    # Task 1.1: Remove worker_id column from users table
    op.drop_constraint("uq_users_worker_id", "users")
    op.drop_column("users", "worker_id")
