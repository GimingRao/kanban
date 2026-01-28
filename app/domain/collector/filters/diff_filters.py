from __future__ import annotations

from app.domain.collector.filters.base import Filter, FilterContext
from app.domain.processor.filters import is_file_excluded


class DiffContext(FilterContext):
    """Diff 过滤上下文。"""

    def __init__(self, moved_new_paths: set[str], moved_old_paths: set[str]):
        self.moved_new_paths = moved_new_paths
        self.moved_old_paths = moved_old_paths
        self.added: int | None = None
        self.deleted: int | None = None

    def set_stats(self, added: int, deleted: int) -> None:
        self.added = added
        self.deleted = deleted


class MovedNewFileFilter(Filter):
    """过滤已识别为文件移动的新增文件 diff。"""

    def filter(self, diff, ctx: DiffContext) -> bool:
        new_path = diff.get("new_path") or ""
        return new_path in ctx.moved_new_paths


class MovedOldFileFilter(Filter):
    """过滤已识别为文件移动的删除文件 diff。"""

    def filter(self, diff, ctx: DiffContext) -> bool:
        old_path = diff.get("old_path") or ""
        return old_path in ctx.moved_old_paths


class RenamedWithoutDiffFilter(Filter):
    """过滤 renamed 但无 diff 的文件。"""

    def filter(self, diff, ctx: DiffContext) -> bool:
        return diff.get("renamed_file") and not diff.get("diff")


class ExcludedExtensionFilter(Filter):
    """过滤被排除的扩展名。"""

    def filter(self, diff, ctx: DiffContext) -> bool:
        new_path = diff.get("new_path") or diff.get("old_path") or ""
        ext = f".{new_path.rsplit('.', 1)[-1]}" if "." in new_path else None
        return is_file_excluded(ext)


class EmptyDiffFilter(Filter):
    """过滤空 diff（added=0, deleted=0 且为 renamed）。"""

    def filter(self, diff, ctx: DiffContext) -> bool:
        if ctx.added is None or ctx.deleted is None:
            return False
        return ctx.added == 0 and ctx.deleted == 0 and diff.get("renamed_file")
