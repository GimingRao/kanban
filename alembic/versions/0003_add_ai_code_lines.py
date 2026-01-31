"""add ai_code_lines table

Revision ID: 0003_add_ai_code_lines
Revises: 0002_add_ai_code_tracking
Create Date: 2026-01-31

This migration adds:
1. ai_code_lines table for storing individual code lines from AI-generated diffs
2. Indexes for efficient line matching and record lookup
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0003_add_ai_code_lines"
down_revision = "0002_add_ai_code_tracking"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Task 1.4: Create ai_code_lines table
    op.create_table(
        "ai_code_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("record_id", sa.Integer(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("line_content", sa.Text(), nullable=False),
        sa.Column("line_content_normalized", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["record_id"], ["ai_code_records.id"]),
    )

    # Task 1.5: Create composite index on (record_id, line_number)
    op.create_index(
        "ix_ai_code_lines_record_line",
        "ai_code_lines",
        ["record_id", "line_number"]
    )

    # Task 1.6: Create index on line_content_normalized
    op.create_index(
        "ix_ai_code_lines_normalized",
        "ai_code_lines",
        ["line_content_normalized"]
    )


def downgrade() -> None:
    # Drop indexes
    op.drop_index("ix_ai_code_lines_normalized", table_name="ai_code_lines")
    op.drop_index("ix_ai_code_lines_record_line", table_name="ai_code_lines")

    # Drop table
    op.drop_table("ai_code_lines")
