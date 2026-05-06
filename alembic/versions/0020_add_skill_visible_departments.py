"""add skill_visible_departments for department-based visibility

Revision ID: 0020_add_skill_visible_departments
Revises: 0019_add_repo_aliases_json
Create Date: 2026-05-06
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0020_add_skill_visible_departments"
down_revision = "0019_add_repo_aliases_json"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create skill_visible_departments table."""
    op.create_table(
        "skill_visible_departments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("skill_id", sa.Integer(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("skill_id", "department_id", name="uq_skill_visible_dept_skill_dept"),
    )
    op.create_index("ix_skill_visible_dept_skill_id", "skill_visible_departments", ["skill_id"], unique=False)
    op.create_index("ix_skill_visible_dept_department_id", "skill_visible_departments", ["department_id"], unique=False)


def downgrade() -> None:
    """Drop skill_visible_departments table."""
    op.drop_index("ix_skill_visible_dept_department_id", table_name="skill_visible_departments")
    op.drop_index("ix_skill_visible_dept_skill_id", table_name="skill_visible_departments")
    op.drop_table("skill_visible_departments")
