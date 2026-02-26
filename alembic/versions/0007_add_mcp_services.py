"""add mcp services management tables

Revision ID: 0007_add_mcp_services
Revises: 0006_add_skills_and_mcps
Create Date: 2026-02-26
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0007_add_mcp_services"
down_revision = "0006_add_skills_and_mcps"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create mcp_services table
    op.create_table(
        "mcp_services",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False, unique=True),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("service_type", sa.String(length=50), nullable=False),
        sa.Column("command", sa.String(length=500), nullable=True),
        sa.Column("args", sa.Text(), nullable=True),
        sa.Column("url", sa.String(length=500), nullable=True),
        sa.Column("enabled", sa.Boolean(), default=True, nullable=False),
        sa.Column("timeout", sa.Integer(), default=30, nullable=False),
        sa.Column("created_at", sa.DateTime(), default=sa.func.utcnow(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), default=sa.func.utcnow(), onupdate=sa.func.utcnow(), nullable=False),
    )
    op.create_unique_constraint("uq_mcp_services_name", "mcp_services", ["name"])
    op.create_index("ix_mcp_services_name", "mcp_services", ["name"])
    op.create_index("ix_mcp_services_enabled", "mcp_services", ["enabled"])
    op.create_index("ix_mcp_services_type", "mcp_services", ["service_type"])

    # Create mcp_configs table
    op.create_table(
        "mcp_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("service_id", sa.Integer(), sa.ForeignKey("mcp_services.id"), nullable=False),
        sa.Column("key", sa.String(length=255), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("value_type", sa.String(length=20), default="string", nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), default=sa.func.utcnow(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), default=sa.func.utcnow(), onupdate=sa.func.utcnow(), nullable=False),
    )
    op.create_unique_constraint("uq_mcp_configs_service_key", "mcp_configs", ["service_id", "key"])
    op.create_index("ix_mcp_configs_service_id", "mcp_configs", ["service_id"])
    op.create_index("ix_mcp_configs_key", "mcp_configs", ["key"])


def downgrade() -> None:
    # Drop configs table first (due to foreign key constraint)
    op.drop_index("ix_mcp_configs_key", table_name="mcp_configs")
    op.drop_index("ix_mcp_configs_service_id", table_name="mcp_configs")
    op.drop_constraint("uq_mcp_configs_service_key", "mcp_configs", type_="unique")
    op.drop_table("mcp_configs")

    # Drop services table
    op.drop_index("ix_mcp_services_type", table_name="mcp_services")
    op.drop_index("ix_mcp_services_enabled", table_name="mcp_services")
    op.drop_index("ix_mcp_services_name", table_name="mcp_services")
    op.drop_constraint("uq_mcp_services_name", "mcp_services", type_="unique")
    op.drop_table("mcp_services")
