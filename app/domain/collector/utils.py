from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.models import CommitStat


def build_moved_files_index(diff_items: list[dict]) -> tuple[set[str], set[str]]:
    moved_new_paths: set[str] = set()
    moved_old_paths: set[str] = set()
    for diff in diff_items:
        if diff.get("renamed_file"):
            new_path = diff.get("new_path") or ""
            old_path = diff.get("old_path") or ""
            if new_path:
                moved_new_paths.add(new_path)
            if old_path:
                moved_old_paths.add(old_path)
    return moved_new_paths, moved_old_paths


def commit_exists(session: Session, commit_ref: str) -> bool:
    """检查指定提交地址或 SHA 是否已存在。"""
    normalized_ref = (commit_ref or "").strip()
    if not normalized_ref:
        return False
    stmt = select(CommitStat.id).where(
        or_(
            CommitStat.commit_url == normalized_ref,
            CommitStat.commit_url.like(f"%/{normalized_ref}"),
        )
    )
    existing = session.execute(stmt).first()
    return existing is not None
