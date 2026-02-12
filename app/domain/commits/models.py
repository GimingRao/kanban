"""Commits domain models."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class DepartmentRef(BaseModel):
    """Department reference."""

    id: int
    name: str


class CommitDetail(BaseModel):
    """Commit detail information."""

    id: int
    sha: str
    message: str
    committed_at: datetime


class UserRef(BaseModel):
    """User reference."""

    id: int
    name: str
    username: str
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


class CommitsResponse(BaseModel):
    """Commits response."""

    view: str
    period: str
    pagination: PaginationInfo
    items: list[CommitItem]
