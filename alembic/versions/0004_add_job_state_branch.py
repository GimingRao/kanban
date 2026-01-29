"""add branch to job_state

Revision ID: 0004_add_job_state_branch
Revises: 0003_remove_user_repo_id
Create Date: 2026-01-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_add_job_state_branch"
down_revision = "0003_remove_user_repo_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "job_state",
        sa.Column("branch", sa.String(length=255), nullable=False, server_default="main"),
    )
    op.drop_constraint("job_state_repo_id_key", "job_state", type_="unique")
    op.create_unique_constraint(
        "uq_job_state_repo_branch",
        "job_state",
        ["repo_id", "branch"],
    )
    op.create_index(
        "ix_job_state_repo_branch",
        "job_state",
        ["repo_id", "branch"],
    )
    op.alter_column("job_state", "branch", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_job_state_repo_branch", table_name="job_state")
    op.drop_constraint("uq_job_state_repo_branch", "job_state", type_="unique")
    op.create_unique_constraint("job_state_repo_id_key", "job_state", ["repo_id"])
    op.drop_column("job_state", "branch")
