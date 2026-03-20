"""新增用户认证字段与服务端会话表。

Revision ID: 0012_add_user_auth_fields
Revises: 0011_commit_stats_diff
Create Date: 2026-03-19
"""
from __future__ import annotations

import base64
import hashlib
import os

from alembic import op
import sqlalchemy as sa


revision = "0012_add_user_auth_fields"
down_revision = "0011_commit_stats_diff"
branch_labels = None
depends_on = None

_DEFAULT_PASSWORD = "123456"
_PBKDF2_ITERATIONS = 120000


def upgrade() -> None:
    """为 users 表补充认证字段，并新增 auth_sessions 表。"""
    connection = op.get_bind()

    _normalize_existing_emails(connection)
    duplicate_emails = _find_duplicate_emails(connection)
    if duplicate_emails:
        conflict_list = ", ".join(duplicate_emails)
        raise RuntimeError(f"duplicate normalized emails found before migration: {conflict_list}")

    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("password_hash", sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column(
                "must_change_password",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            )
        )
        batch_op.add_column(sa.Column("last_login_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "status",
                sa.String(length=32),
                nullable=False,
                server_default="active",
            )
        )
        batch_op.add_column(
            sa.Column(
                "created_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.func.now(),
            )
        )
        batch_op.add_column(
            sa.Column(
                "updated_at",
                sa.DateTime(),
                nullable=False,
                server_default=sa.func.now(),
            )
        )

    default_password_hash = _hash_password(_DEFAULT_PASSWORD)
    connection.execute(
        sa.text(
            """
            UPDATE users
            SET password_hash = :password_hash,
                status = COALESCE(NULLIF(status, ''), 'active'),
                must_change_password = COALESCE(must_change_password, true)
            WHERE password_hash IS NULL OR password_hash = ''
            """
        ),
        {"password_hash": default_password_hash},
    )

    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column("password_hash", existing_type=sa.String(length=255), nullable=False)
        batch_op.drop_index("ix_users_email")
        batch_op.create_index("ix_users_email", ["email"], unique=True)

    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("session_token_hash", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("last_accessed_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("session_token_hash", name="uq_auth_sessions_token_hash"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])
    op.create_index("ix_auth_sessions_token_hash", "auth_sessions", ["session_token_hash"], unique=True)


def downgrade() -> None:
    """回滚用户认证字段和 auth_sessions 表。"""
    op.drop_index("ix_auth_sessions_token_hash", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_expires_at", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index("ix_users_email")
        batch_op.create_index("ix_users_email", ["email"], unique=False)
        batch_op.drop_column("updated_at")
        batch_op.drop_column("created_at")
        batch_op.drop_column("status")
        batch_op.drop_column("last_login_at")
        batch_op.drop_column("must_change_password")
        batch_op.drop_column("password_hash")


def _normalize_existing_emails(connection) -> None:
    """迁移前统一清洗历史邮箱，去空格并转为小写。"""
    connection.execute(
        sa.text(
            """
            UPDATE users
            SET email = LOWER(TRIM(email))
            WHERE email IS NOT NULL
            """
        )
    )
    connection.execute(
        sa.text(
            """
            UPDATE users
            SET email = NULL
            WHERE email = ''
            """
        )
    )


def _find_duplicate_emails(connection) -> list[str]:
    """查找清洗后的重复邮箱，阻止唯一索引直接失败。"""
    rows = connection.execute(
        sa.text(
            """
            SELECT email
            FROM users
            WHERE email IS NOT NULL
            GROUP BY email
            HAVING COUNT(*) > 1
            ORDER BY email
            """
        )
    ).fetchall()
    return [str(row[0]) for row in rows]


def _hash_password(password: str) -> str:
    """使用 PBKDF2 生成兼容应用侧校验的密码哈希。"""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return (
        f"pbkdf2_sha256${_PBKDF2_ITERATIONS}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(digest).decode('ascii')}"
    )
