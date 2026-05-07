"""add created_at and updated_at to skills

Revision ID: 0021_add_skill_timestamps
Revises: 0020_skill_visible_depts
Create Date: 2026-05-07
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0021_add_skill_timestamps"
down_revision = "0020_skill_visible_depts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add created_at and updated_at columns to skills table."""
    op.add_column("skills", sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False))
    op.add_column("skills", sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_skills_created_at", "skills", ["created_at"])


def downgrade() -> None:
    """Remove created_at and updated_at columns from skills table."""
    op.drop_index("ix_skills_created_at", table_name="skills")
    op.drop_column("skills", "updated_at")
    op.drop_column("skills", "created_at")
