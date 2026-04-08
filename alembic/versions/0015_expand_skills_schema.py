"""扩展 skills 表结构并新增标签关联表。

Revision ID: 0015_expand_skills_schema
Revises: 0014_skills_and_admin_flag
Create Date: 2026-04-07
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0015_expand_skills_schema"
down_revision = "0014_skills_and_admin_flag"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """扩展 Skill 主表并新增标签多对多关系表。"""
    op.add_column("skills", sa.Column("description", sa.Text(), nullable=False, server_default=""))
    op.add_column("skills", sa.Column("skill_md_content", sa.Text(), nullable=False, server_default=""))
    op.add_column("skills", sa.Column("path", sa.String(length=1024), nullable=False, server_default=""))

    op.alter_column("skills", "description", server_default=None)
    op.alter_column("skills", "skill_md_content", server_default=None)
    op.alter_column("skills", "path", server_default=None)

    op.drop_index("ix_skills_updated_at", table_name="skills")
    op.drop_column("skills", "updated_at")

    op.create_table(
        "labels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.UniqueConstraint("name", name="uq_labels_name"),
    )
    op.create_index("ix_labels_name", "labels", ["name"], unique=True)

    op.create_table(
        "skill_labels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("skill_id", sa.Integer(), nullable=False),
        sa.Column("label_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["label_id"], ["labels.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("skill_id", "label_id", name="uq_skill_labels_skill_label"),
    )
    op.create_index("ix_skill_labels_skill_id", "skill_labels", ["skill_id"], unique=False)
    op.create_index("ix_skill_labels_label_id", "skill_labels", ["label_id"], unique=False)


def downgrade() -> None:
    """回滚 Skill 扩展字段和标签关联表。"""
    op.drop_index("ix_skill_labels_label_id", table_name="skill_labels")
    op.drop_index("ix_skill_labels_skill_id", table_name="skill_labels")
    op.drop_table("skill_labels")

    op.drop_index("ix_labels_name", table_name="labels")
    op.drop_table("labels")

    op.add_column(
        "skills",
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.alter_column("skills", "updated_at", server_default=None)
    op.create_index("ix_skills_updated_at", "skills", ["updated_at"], unique=False)

    op.drop_column("skills", "path")
    op.drop_column("skills", "skill_md_content")
    op.drop_column("skills", "description")
