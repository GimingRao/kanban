from __future__ import annotations

import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import CommitStat


def build_moved_files_index(diff_items: list[dict]) -> tuple[set[str], set[str]]:
    """构建被移动文件的索引。

    通过分析 diff 项，识别出被移动的文件，并返回移动后的新路径和移动前的旧路径。

    Args:
        diff_items: Git diff 列表，每个元素包含文件的变更信息（如 old_path, new_path,
                   deleted_file, new_file, renamed_file 等字段）。

    Returns:
        包含两个集合的元组：
        - 第一个集合是被移动文件的新路径
        - 第二个集合是被移动文件的旧路径
    """
    deleted_filenames = {
        os.path.basename(diff.get("old_path") or ""): diff.get("old_path")
        for diff in diff_items
        if diff.get("deleted_file") and not diff.get("renamed_file")
    }
    moved_new_paths = {
        diff.get("new_path") for diff in diff_items
        if diff.get("new_file") and os.path.basename(
            diff.get("new_path") or ""
        ) in deleted_filenames
    }
    moved_old_paths = set(deleted_filenames.values()) & {
        diff.get("old_path") for diff in diff_items
        if diff.get("new_file") and os.path.basename(
            diff.get("new_path") or ""
        ) in deleted_filenames
    }
    return moved_new_paths, moved_old_paths


def commit_exists(session: Session, commit_sha: str) -> bool:
    """检查指定的 commit 是否已在数据库中存在。

    Args:
        session: SQLAlchemy 数据库会话
        commit_sha: 要检查的 commit SHA 值

    Returns:
        如果 commit 已存在返回 True，否则返回 False
    """
    stmt = select(CommitStat.id).where(CommitStat.commit_sha == commit_sha)
    return session.execute(stmt).first() is not None
