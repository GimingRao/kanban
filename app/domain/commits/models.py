"""Commits domain models."""

from datetime import datetime

from pydantic import BaseModel


class DepartmentRef(BaseModel):
    """Department reference."""

    id: int
    name: str


class CommitDetail(BaseModel):
    """Commit detail information."""

    id: int
    url: str
    message: str
    committed_at: datetime


class UserRef(BaseModel):
    """User reference."""

    id: int
    name: str
    git_name: str | None
    department: DepartmentRef


class RepoRef(BaseModel):
    """Repository reference."""

    id: int
    name: str
    web_url: str


class CommitStats(BaseModel):
    """Commit statistics."""

    additions: int
    files_changed: int
    ai_lines: int
    human_lines: int
    ai_ratio: float


class CommitItem(BaseModel):
    """Commit item."""

    commit: CommitDetail
    user: UserRef
    repo: RepoRef
    stats: CommitStats


class PaginationInfo(BaseModel):
    """Pagination information."""

    total: int
    page: int
    page_size: int
    total_pages: int


class PeriodInfo(BaseModel):
    """时间区间信息。"""

    start_date: str
    end_date: str


class CommitsResponse(BaseModel):
    """Commits response."""

    view: str
    period: PeriodInfo
    pagination: PaginationInfo
    items: list[CommitItem]


# ── Deletion models ────────────────────────────────────────────


class DeleteCommitsRequest(BaseModel):
    """Batch delete request."""

    commit_ids: list[int]
    reason: str


class DeleteCommitsResult(BaseModel):
    """Result of a batch delete operation."""

    submission_id: str
    deleted_count: int
    already_deleted: int
    not_found: int
    failed_count: int
    errors: list[str]


class DeletionLogItem(BaseModel):
    """Single deletion log entry (list view)."""

    id: int
    submission_id: str
    admin_user_id: int
    admin_name: str
    reason: str
    commit_count: int
    created_at: datetime


class DeletionLogDetail(BaseModel):
    """Deletion log entry with commit IDs."""

    id: int
    submission_id: str
    admin_user_id: int
    admin_name: str
    reason: str
    commit_count: int
    commit_ids: list[int]
    created_at: datetime


class DeletionLogsResponse(BaseModel):
    """Paginated deletion logs response."""

    items: list[DeletionLogItem]
    pagination: PaginationInfo
