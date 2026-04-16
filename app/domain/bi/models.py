"""BI overview response models."""

from __future__ import annotations

from pydantic import BaseModel

from app.domain.leaderboard.models import DepartmentInfo, MetricsInfo, PeriodInfo, UserInfo
from app.domain.metrics.models import DataPointMetric, SummaryMetrics


class RankingRules(BaseModel):
    """Ranking rules for BI leaderboard cards."""

    min_total_lines: int
    min_commits: int


class SummaryBlock(BaseModel):
    """Summary block for a fixed date window."""

    period: PeriodInfo
    summary: SummaryMetrics


class TrendBlock(BaseModel):
    """Trend block for a fixed date window."""

    period: PeriodInfo
    data_points: list[DataPointMetric]
    summary: SummaryMetrics


class UserTopItem(BaseModel):
    """Personal top item with confidence metadata."""

    rank: int
    user: UserInfo
    metrics: MetricsInfo
    qualified: bool
    commits_count: int


class DepartmentTopItem(BaseModel):
    """Department top item with confidence metadata."""

    rank: int
    department: DepartmentInfo
    metrics: MetricsInfo
    qualified: bool
    commits_count: int


class LeaderboardsBlock(BaseModel):
    """BI leaderboard block."""

    personal_rules: RankingRules
    department_level2_rules: RankingRules
    department_level3_rules: RankingRules
    personal_top3: list[UserTopItem]
    department_level2_top3: list[DepartmentTopItem]
    department_level3_top3: list[DepartmentTopItem]


class SkillsOverview(BaseModel):
    """Aggregated skill counts for the BI home page."""

    total_skills: int
    total_downloads: int
    total_stars: int


class AIHomeOverviewResponse(BaseModel):
    """BI home overview response."""

    generated_at: str
    today: SummaryBlock
    last_7_days: SummaryBlock
    trend: TrendBlock
    leaderboards: LeaderboardsBlock
    skills_overview: SkillsOverview
