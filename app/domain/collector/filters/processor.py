from __future__ import annotations

from app.domain.collector.filters.commit_filters import CommitContext
from app.domain.collector.filters.diff_filters import DiffContext


class FilterProcessor:
    """过滤器处理器，自动发现并调用所有过滤器。"""

    def __init__(self) -> None:
        self._commit_filters = None
        self._diff_filters = None

    @property
    def commit_filters(self):
        if self._commit_filters is None:
            from app.domain.collector.filters.commit_filters import (
                EmptyShaFilter,
                ExistingCommitFilter,
                MergeCommitFilter,
                RevertedCommitFilter,
            )

            self._commit_filters = [
                EmptyShaFilter(),
                ExistingCommitFilter(),
                MergeCommitFilter(),
                RevertedCommitFilter(),
            ]
        return self._commit_filters

    @property
    def diff_filters(self):
        if self._diff_filters is None:
            from app.domain.collector.filters.diff_filters import (
                EmptyDiffFilter,
                ExcludedExtensionFilter,
                MovedNewFileFilter,
                MovedOldFileFilter,
                RenamedWithoutDiffFilter,
            )

            self._diff_filters = [
                MovedNewFileFilter(),
                MovedOldFileFilter(),
                RenamedWithoutDiffFilter(),
                ExcludedExtensionFilter(),
                EmptyDiffFilter(),
            ]
        return self._diff_filters

    def should_skip_commit(self, commit, ctx: CommitContext) -> bool:
        """检查 commit 是否应该被跳过。"""
        return any(filter_item.filter(commit, ctx) for filter_item in self.commit_filters)

    def should_skip_diff(self, diff, ctx: DiffContext) -> bool:
        """检查 diff 是否应该被跳过。"""
        return any(filter_item.filter(diff, ctx) for filter_item in self.diff_filters)
