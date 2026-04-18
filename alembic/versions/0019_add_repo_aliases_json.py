"""add repo aliases json

Revision ID: 0019_add_repo_aliases_json
Revises: 0018_add_skill_stars
Create Date: 2026-04-18
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0019_add_repo_aliases_json"
down_revision = "0018_add_skill_stars"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """给仓库表增加 aliases_json 字段。"""
    op.add_column("repos", sa.Column("aliases_json", sa.Text(), nullable=True))


def downgrade() -> None:
    """回滚仓库 aliases_json 字段。"""
    op.drop_column("repos", "aliases_json")
