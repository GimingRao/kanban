"""add departments table

Revision ID: 0002_add_departments
Revises: 0001_init
Create Date: 2026-01-28
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_add_departments"
down_revision = "0001_init"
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

    op.add_column("users", sa.Column("department_id", sa.Integer(), nullable=True))
    op.create_index("ix_users_department_id", "users", ["department_id"])
    op.create_foreign_key(
        "fk_users_department_id_departments",
        "users",
        "departments",
        ["department_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_users_department_id_departments", "users", type_="foreignkey"
    )
    op.drop_index("ix_users_department_id", table_name="users")
    op.drop_column("users", "department_id")
    op.drop_index("ix_departments_parent_id", table_name="departments")
    op.drop_index("ix_departments_path", table_name="departments")
    op.drop_table("departments")
