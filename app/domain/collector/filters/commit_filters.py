from __future__ import annotations

from sqlalchemy.orm import Session

from app.domain.collector.filters.base import Filter, FilterContext
from app.domain.collector.utils import commit_exists


class CommitContext(FilterContext):
    """Commit 过滤上下文。"""

    def __init__(self, repo_id: int, session: Session, reverted_shas: set[str]):
        self.repo_id = repo_id
        self.session = session
        self.reverted_shas = reverted_shas


class EmptyShaFilter(Filter):
    """过滤空 SHA 的 commit。"""

    def filter(self, commit, ctx: CommitContext) -> bool:
        commit_sha = commit.id or commit.short_id
        return not commit_sha


class ExistingCommitFilter(Filter):
    """过滤已存在的 commit。"""

    def filter(self, commit, ctx: CommitContext) -> bool:
        commit_sha = commit.id or commit.short_id
        return commit_exists(ctx.session, commit_sha)


class MergeCommitFilter(Filter):
    """过滤合并提交（多 parent）。"""

    def filter(self, commit, ctx: CommitContext) -> bool:
        parents = commit.parent_ids or []
        return len(parents) > 1


class RevertedCommitFilter(Filter):
    """过滤被 revert 的提交。"""

    def filter(self, commit, ctx: CommitContext) -> bool:
        commit_sha = commit.id or commit.short_id
        return commit_sha in ctx.reverted_shas
