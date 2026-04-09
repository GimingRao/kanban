"""新增项目标签关联表。

Revision ID: 0017_add_project_labels
Revises: 0016_skill_download_name
Create Date: 2026-04-09
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0017_add_project_labels"
down_revision = "0016_skill_download_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """创建项目标签多对多关联表。"""
    op.create_table(
        "project_labels",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_name", sa.String(length=255), nullable=False),
        sa.Column("label_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["label_id"], ["labels.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_name", "label_id", name="uq_project_labels_project_label"),
    )
    op.create_index("ix_project_labels_project_name", "project_labels", ["project_name"], unique=False)
    op.create_index("ix_project_labels_label_id", "project_labels", ["label_id"], unique=False)


def downgrade() -> None:
    """删除项目标签关联表。"""
    op.drop_index("ix_project_labels_label_id", table_name="project_labels")
    op.drop_index("ix_project_labels_project_name", table_name="project_labels")
    op.drop_table("project_labels")
