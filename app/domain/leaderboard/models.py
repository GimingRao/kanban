"""Leaderboard domain models."""

from pydantic import BaseModel


class DepartmentInfo(BaseModel):
    """Department information."""

    id: int
    name: str
    path: str
    level: int


class DepartmentRef(BaseModel):
    """Department reference."""

    id: int | None = None
    name: str


class UserInfo(BaseModel):
    """User information."""

    id: int
    name: str
    git_name: str | None
    department: DepartmentRef


class MetricsInfo(BaseModel):
    """Metrics information."""

    total_lines: int
    ai_lines: int
    human_lines: int
    ai_ratio: float


class RulesInfo(BaseModel):
    """Applied qualification rules."""

    min_total_lines: int
    min_commits: int


class DepartmentLeaderboardItem(BaseModel):
    """Department leaderboard item."""

    rank: int
    department: DepartmentInfo
    metrics: MetricsInfo
    commits_count: int
    qualified: bool


class UserLeaderboardItem(BaseModel):
    """User leaderboard item."""

    rank: int
    user: UserInfo
    metrics: MetricsInfo
    commits_count: int
    qualified: bool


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


class DepartmentLeaderboardResponse(BaseModel):
    """Department leaderboard response."""

    view: str
    period: PeriodInfo
    sort: str
    rules: RulesInfo
    items: list[DepartmentLeaderboardItem]
    pagination: PaginationInfo


class UserLeaderboardResponse(BaseModel):
    """User leaderboard response."""

    view: str
    period: PeriodInfo
    sort: str
    rules: RulesInfo
    items: list[UserLeaderboardItem]
    pagination: PaginationInfo
