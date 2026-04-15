"""add per-user skill stars

Revision ID: 0018_add_skill_stars
Revises: 0017_add_project_labels
Create Date: 2026-04-15
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0018_add_skill_stars"
down_revision = "0017_add_project_labels"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create skill_stars table for per-user skill starring."""
    op.create_table(
        "skill_stars",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("skill_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("skill_id", "user_id", name="uq_skill_stars_skill_user"),
    )
    op.create_index("ix_skill_stars_skill_id", "skill_stars", ["skill_id"], unique=False)
    op.create_index("ix_skill_stars_user_id", "skill_stars", ["user_id"], unique=False)


def downgrade() -> None:
    """Drop skill_stars table."""
    op.drop_index("ix_skill_stars_user_id", table_name="skill_stars")
    op.drop_index("ix_skill_stars_skill_id", table_name="skill_stars")
    op.drop_table("skill_stars")
