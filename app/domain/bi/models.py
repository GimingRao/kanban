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


class SkillsOverview(BaseModel):
    """Aggregated skill counts for the BI home page."""

    total_skills: int
    total_downloads: int
    total_stars: int


class SummaryCardsBlock(BaseModel):
    """Summary card payloads for the overview page."""

    today: SummaryBlock
    last_7_days: SummaryBlock
    skills: SkillsOverview


class DistributionBucket(BaseModel):
    """A single AI ratio bucket count."""

    key: str
    label: str
    min_ratio: float
    max_ratio: float
    count: int


class DistributionScopeBlock(BaseModel):
    """Distribution buckets for a ranking scope."""

    scope: str
    label: str
    total_entities: int
    qualified_entities: int
    buckets: list[DistributionBucket]


class DistributionBlock(BaseModel):
    """Overview distribution payload."""

    period: PeriodInfo
    scopes: list[DistributionScopeBlock]


class RankingsBlock(BaseModel):
    """Expanded overview rankings block."""

    period: PeriodInfo
    personal_rules: RankingRules
    department_level2_rules: RankingRules
    department_level3_rules: RankingRules
    personal_top10: list[UserTopItem]
    department_level2_topn: list[DepartmentTopItem]
    department_level3_heatmap_items: list[DepartmentTopItem]


class SkillTagCompositionItem(BaseModel):
    """Top skill label item for overview composition."""

    tag: str
    count: int
    ratio: float


class SkillTagCompositionBlock(BaseModel):
    """Skill tag composition payload."""

    total_labeled_skills: int
    top_tags: list[SkillTagCompositionItem]


class AIHomeOverviewResponse(BaseModel):
    """BI home overview response."""

    generated_at: str
    summary_cards: SummaryCardsBlock
    trend: TrendBlock
    distribution: DistributionBlock
    rankings: RankingsBlock
    skill_tag_composition: SkillTagCompositionBlock
