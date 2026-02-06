"""add patch_fingerprint and deduplicate legacy commit stats

Revision ID: 0005_add_patch_fingerprint
Revises: 0004_remove_deleted_fields
Create Date: 2026-02-06
"""
from __future__ import annotations

from datetime import datetime
import hashlib

from alembic import op
import sqlalchemy as sa


revision = "0005_add_patch_fingerprint"
down_revision = "0004_remove_deleted_fields"
branch_labels = None
depends_on = None


def _normalize_message(message: str | None) -> str:
    return (message or "").strip().lower()


def _to_day_string(committed_at: object) -> str:
    """将 committed_at 统一转换为 YYYY-MM-DD 字符串。"""
    if isinstance(committed_at, datetime):
        return committed_at.date().isoformat()
    text = str(committed_at or "").strip()
    if not text:
        return "1970-01-01"
    if "T" in text:
        return text.split("T", 1)[0]
    if " " in text:
        return text.split(" ", 1)[0]
    return text[:10]


def _build_legacy_fingerprint(row: dict[str, object]) -> str:
    """基于存量可用字段生成稳定指纹，保证迁移期可唯一。"""
    material = "|".join(
        [
            str(row.get("repo_id") or ""),
            str(row.get("user_id") or ""),
            str(row.get("committed_at") or ""),
            str(row.get("additions") or 0),
            str(row.get("files_changed") or 0),
            _normalize_message(row.get("message")),  # type: ignore[arg-type]
            str(row.get("commit_sha") or ""),
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def upgrade() -> None:
    op.add_column(
        "commit_stats",
        sa.Column("patch_fingerprint", sa.String(length=64), nullable=True),
    )

    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            """
            SELECT id, repo_id, user_id, commit_sha, committed_at, additions, files_changed, message
            FROM commit_stats
            ORDER BY id ASC
            """
        )
    ).mappings().all()

    # 迁移阶段按照“最早记录优先”去除明显重复，避免新增唯一约束失败。
    seen_keys: dict[tuple[object, ...], int] = {}
    duplicate_rows: list[dict[str, object]] = []
    for row in rows:
        dedup_key = (
            row["repo_id"],
            row["user_id"],
            row["committed_at"],
            row["additions"],
            row["files_changed"],
            _normalize_message(row["message"]),  # type: ignore[arg-type]
        )
        if dedup_key in seen_keys:
            duplicate_rows.append(dict(row))
            continue
        seen_keys[dedup_key] = int(row["id"])  # type: ignore[arg-type]

    for row in duplicate_rows:
        conn.execute(
            sa.text(
                """
                UPDATE daily_stats
                SET
                    added = CASE WHEN added >= :additions THEN added - :additions ELSE 0 END,
                    commits_count = CASE WHEN commits_count > 0 THEN commits_count - 1 ELSE 0 END
                WHERE repo_id = :repo_id
                  AND user_id = :user_id
                  AND day = :day_value
                """
            ),
            {
                "additions": int(row.get("additions") or 0),
                "repo_id": int(row.get("repo_id") or 0),
                "user_id": int(row.get("user_id") or 0),
                "day_value": _to_day_string(row.get("committed_at")),
            },
        )
        conn.execute(
            sa.text("DELETE FROM commit_stats WHERE id = :id_value"),
            {"id_value": int(row.get("id") or 0)},
        )

    remained_rows = conn.execute(
        sa.text(
            """
            SELECT id, repo_id, user_id, commit_sha, committed_at, additions, files_changed, message
            FROM commit_stats
            ORDER BY id ASC
            """
        )
    ).mappings().all()
    for row in remained_rows:
        fingerprint = _build_legacy_fingerprint(dict(row))
        conn.execute(
            sa.text(
                """
                UPDATE commit_stats
                SET patch_fingerprint = :patch_fingerprint
                WHERE id = :id_value
                """
            ),
            {
                "patch_fingerprint": fingerprint,
                "id_value": int(row["id"]),  # type: ignore[arg-type]
            },
        )

    op.alter_column(
        "commit_stats",
        "patch_fingerprint",
        existing_type=sa.String(length=64),
        nullable=False,
    )
    op.create_unique_constraint(
        "uq_commit_stats_repo_patch_fingerprint",
        "commit_stats",
        ["repo_id", "patch_fingerprint"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_commit_stats_repo_patch_fingerprint",
        "commit_stats",
        type_="unique",
    )
    op.drop_column("commit_stats", "patch_fingerprint")

