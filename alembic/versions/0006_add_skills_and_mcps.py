"""add skills and mcps tables

Revision ID: 0006_add_skills_and_mcps
Revises: 0005_add_patch_fingerprint
Create Date: 2026-02-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0006_add_skills_and_mcps"
down_revision = "0005_add_patch_fingerprint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create skills table
    op.create_table(
        "skills",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("icon", sa.String(length=100), nullable=True),
        sa.Column("color", sa.String(length=20), nullable=True),
        sa.Column("is_active", sa.Boolean(), default=True, nullable=False),
        sa.Column("display_order", sa.Integer(), default=0, nullable=False),
        sa.Column("created_at", sa.DateTime(), default=sa.func.utcnow(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), default=sa.func.utcnow(), onupdate=sa.func.utcnow(), nullable=False),
    )
    op.create_index("ix_skills_slug", "skills", ["slug"], unique=True)
    op.create_index("ix_skills_category", "skills", ["category"])
    op.create_index("ix_skills_is_active", "skills", ["is_active"])

    # Create mcps table
    op.create_table(
        "mcps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("version", sa.String(length=50), nullable=True),
        sa.Column("author", sa.String(length=255), nullable=True),
        sa.Column("repository_url", sa.String(length=512), nullable=True),
        sa.Column("homepage_url", sa.String(length=512), nullable=True),
        sa.Column("license", sa.String(length=100), nullable=True),
        sa.Column("is_active", sa.Boolean(), default=True, nullable=False),
        sa.Column("display_order", sa.Integer(), default=0, nullable=False),
        sa.Column("created_at", sa.DateTime(), default=sa.func.utcnow(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), default=sa.func.utcnow(), onupdate=sa.func.utcnow(), nullable=False),
    )
    op.create_index("ix_mcps_slug", "mcps", ["slug"], unique=True)
    op.create_index("ix_mcps_is_active", "mcps", ["is_active"])

    # Create user_skills junction table
    op.create_table(
        "user_skills",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("skill_id", sa.Integer(), sa.ForeignKey("skills.id", ondelete="CASCADE"), nullable=False),
        sa.Column("proficiency_level", sa.Integer(), default=1, nullable=False),  # 1-5 scale
        sa.Column("years_of_experience", sa.Integer(), default=0, nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), default=sa.func.utcnow(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), default=sa.func.utcnow(), onupdate=sa.func.utcnow(), nullable=False),
    )
    op.create_unique_constraint("uq_user_skills_user_skill", "user_skills", ["user_id", "skill_id"])
    op.create_index("ix_user_skills_user_id", "user_skills", ["user_id"])
    op.create_index("ix_user_skills_skill_id", "user_skills", ["skill_id"])

    # Create mcp_skills junction table (many-to-many relationship between MCPs and Skills)
    op.create_table(
        "mcp_skills",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mcp_id", sa.Integer(), sa.ForeignKey("mcps.id", ondelete="CASCADE"), nullable=False),
        sa.Column("skill_id", sa.Integer(), sa.ForeignKey("skills.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), default=sa.func.utcnow(), nullable=False),
    )
    op.create_unique_constraint("uq_mcp_skills_mcp_skill", "mcp_skills", ["mcp_id", "skill_id"])
    op.create_index("ix_mcp_skills_mcp_id", "mcp_skills", ["mcp_id"])
    op.create_index("ix_mcp_skills_skill_id", "mcp_skills", ["skill_id"])


def downgrade() -> None:
    # Drop junction tables first (due to foreign key constraints)
    op.drop_index("ix_mcp_skills_skill_id", table_name="mcp_skills")
    op.drop_index("ix_mcp_skills_mcp_id", table_name="mcp_skills")
    op.drop_constraint("uq_mcp_skills_mcp_skill", "mcp_skills", type_="unique")
    op.drop_table("mcp_skills")

    op.drop_index("ix_user_skills_skill_id", table_name="user_skills")
    op.drop_index("ix_user_skills_user_id", table_name="user_skills")
    op.drop_constraint("uq_user_skills_user_skill", "user_skills", type_="unique")
    op.drop_table("user_skills")

    # Drop main tables
    op.drop_index("ix_mcps_is_active", table_name="mcps")
    op.drop_index("ix_mcps_slug", table_name="mcps")
    op.drop_table("mcps")

    op.drop_index("ix_skills_is_active", table_name="skills")
    op.drop_index("ix_skills_category", table_name="skills")
    op.drop_index("ix_skills_slug", table_name="skills")
    op.drop_table("skills")
