from __future__ import annotations

from collections import Counter
import hashlib
import re
from typing import Any

from app.domain.processor.filters import filter_lines, is_file_excluded


class DiffContext:
    """Diff 过滤上下文。"""

    def __init__(self, moved_new_paths: set[str], moved_old_paths: set[str]) -> None:
        self.moved_new_paths = moved_new_paths
        self.moved_old_paths = moved_old_paths
        self.added: int | None = None
        self.deleted: int | None = None

    def set_stats(self, added: int, deleted: int) -> None:
        """记录当前 diff 的增删行统计。"""
        self.added = added
        self.deleted = deleted


def build_moved_files_index(diff_items: list[dict[str, Any]]) -> tuple[set[str], set[str]]:
    """构建重命名文件的新旧路径索引。"""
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


def should_skip_diff(diff: dict[str, Any], ctx: DiffContext) -> bool:
    """判断当前 diff 是否应被过滤。"""
    new_path = diff.get("new_path") or ""
    old_path = diff.get("old_path") or ""
    if new_path in ctx.moved_new_paths:
        return True
    if old_path in ctx.moved_old_paths:
        return True
    if diff.get("renamed_file") and not diff.get("diff"):
        return True
    target_path = new_path or old_path
    ext = f".{target_path.rsplit('.', 1)[-1]}" if "." in target_path else None
    if is_file_excluded(ext):
        return True
    if ctx.added is None or ctx.deleted is None:
        return False
    return ctx.added == 0 and ctx.deleted == 0 and bool(diff.get("renamed_file"))


def extract_added_lines(ext: str | None, diff_text: str) -> list[str]:
    """提取并过滤 diff 中的新增行。"""
    added_lines: list[str] = []
    for raw_line in diff_text.splitlines():
        if raw_line.startswith("+++ ") or raw_line.startswith("--- "):
            continue
        if raw_line.startswith("+"):
            added_lines.append(raw_line[1:])
    return filter_lines(ext, added_lines)


def extract_deleted_lines(ext: str | None, diff_text: str) -> list[str]:
    """提取并过滤 diff 中的删除行。"""
    deleted_lines: list[str] = []
    for raw_line in diff_text.splitlines():
        if raw_line.startswith("+++ ") or raw_line.startswith("--- "):
            continue
        if raw_line.startswith("-"):
            deleted_lines.append(raw_line[1:])
    return filter_lines(ext, deleted_lines)


def build_added_content(diff: dict[str, Any], added_lines: list[str]) -> str:
    """根据新增行重建简化版补丁内容。"""
    if not added_lines:
        return ""
    old_path = diff.get("old_path") or diff.get("new_path") or ""
    new_path = diff.get("new_path") or diff.get("old_path") or ""
    lines = [f"--- a/{old_path}", f"+++ b/{new_path}"]
    lines.extend(f"+{line}" for line in added_lines)
    return "\n".join(lines)


def normalize_line_for_fingerprint(line: str) -> str:
    """标准化代码行内容，用于构建稳定指纹。"""
    return re.sub(r"\s+", "", line)


def build_normalized_counter(lines: list[str]) -> Counter[str]:
    """将代码行按去空白后的内容计数。"""
    return Counter(
        normalized
        for line in lines
        if (normalized := normalize_line_for_fingerprint(line))
    )


def count_normalized_added_lines(filtered_added: list[str]) -> int:
    """统计过滤后的规范化行数。"""
    return sum(build_normalized_counter(filtered_added).values())


def build_effective_added_lines(
    filtered_added: list[str],
    filtered_deleted: list[str],
) -> list[str]:
    """构建参与统计和 AI 匹配的有效新增行列表。"""
    if not filtered_added:
        return []

    deleted_counter = build_normalized_counter(filtered_deleted)
    effective_lines: list[str] = []
    for line in filtered_added:
        normalized = normalize_line_for_fingerprint(line)
        if not normalized:
            continue
        if deleted_counter.get(normalized, 0) > 0:
            deleted_counter[normalized] -= 1
            continue
        effective_lines.append(line)
    return effective_lines


def count_effective_added_lines(
    filtered_added: list[str],
    filtered_deleted: list[str],
) -> int:
    """统计有效新增行数，抵消同文件内等价删改。"""
    return count_normalized_added_lines(
        build_effective_added_lines(filtered_added, filtered_deleted)
    )


def count_added_lines(ext: str | None, diff_text: str) -> int:
    """统计单个 diff 的有效新增行数。"""
    filtered_added = extract_added_lines(ext, diff_text)
    filtered_deleted = extract_deleted_lines(ext, diff_text)
    return count_effective_added_lines(filtered_added, filtered_deleted)


def build_diff_patch_signature(diff: dict[str, Any], added_lines: list[str]) -> str:
    """基于单文件新增内容生成稳定签名。"""
    normalized_path = (
        (diff.get("new_path") or diff.get("old_path") or "")
        .replace("\\", "/")
        .lower()
    )
    normalized_counter = Counter(
        normalized
        for line in added_lines
        if (normalized := normalize_line_for_fingerprint(line))
    )
    if not normalized_counter:
        return f"{normalized_path}|no-added"
    serialized_lines = ";".join(
        f"{line}:{count}" for line, count in sorted(normalized_counter.items())
    )
    return f"{normalized_path}|{serialized_lines}"


def build_patch_fingerprint(
    *,
    repo_id: int,
    additions: int,
    files_changed: int,
    diff_signatures: list[str],
    message: str | None,
) -> str:
    """生成 commit 级 patch 指纹。"""
    parts = [
        f"repo={repo_id}",
        f"additions={additions}",
        f"files_changed={files_changed}",
    ]
    if diff_signatures:
        parts.extend(sorted(diff_signatures))
    else:
        parts.append(f"message={(message or '').strip().lower()}")
    material = "\n".join(parts)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
