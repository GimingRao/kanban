"""Metrics domain models."""

from pydantic import BaseModel


class DataPointMetric(BaseModel):
    """Data point metric for trend analysis."""

    year: int
    month: int
    day: int
    date: str
    total_lines: int
    ai_lines: int
    human_lines: int
    ai_ratio: float
    commits_count: int
    active_users: int
    workdays: int


class PeriodInfo(BaseModel):
    """Period information."""

    start: str
    end: str


class EntityInfo(BaseModel):
    """Entity information."""

    type: str
    id: int
    name: str


class UserInfo(BaseModel):
    """用户趋势实体信息。"""

    type: str
    id: int
    name: str
    department_name: str


class SummaryMetrics(BaseModel):
    """Summary metrics."""

    total_lines: int
    ai_lines: int
    human_lines: int
    ai_ratio: float
    total_commits: int
    avg_active_users: float


class DepartmentTrendResponse(BaseModel):
    """Department trend response."""

    entity: EntityInfo
    period: PeriodInfo
    data_points: list[DataPointMetric]
    summary: SummaryMetrics


class RepoTrendResponse(BaseModel):
    """Repository trend response."""

    entity: EntityInfo
    period: PeriodInfo
    data_points: list[DataPointMetric]
    summary: SummaryMetrics


class UserTrendResponse(BaseModel):
    """User trend response."""

    entity: UserInfo
    period: PeriodInfo
    data_points: list[DataPointMetric]
    summary: SummaryMetrics


class ProjectTrendResponse(BaseModel):
    """项目趋势响应。"""

    entity: EntityInfo
    period: PeriodInfo
    data_points: list[DataPointMetric]
    summary: SummaryMetrics
