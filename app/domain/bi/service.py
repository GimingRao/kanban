"""BI overview service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.domain.bi.models import (
    AIHomeOverviewResponse,
    DepartmentTopItem,
    LeaderboardsBlock,
    RankingRules,
    SkillsOverview,
    SummaryBlock,
    TrendBlock,
    UserTopItem,
)
from app.domain.bi.queries import get_department_bi_rankings, get_skills_overview, get_user_bi_rankings
from app.domain.leaderboard.models import DepartmentInfo, DepartmentRef, MetricsInfo, PeriodInfo, UserInfo
from app.domain.metrics.service import get_repo_trend

from app.domain.bi.thresholds import (
    DEPARTMENT_LEVEL2_MIN_COMMITS,
    DEPARTMENT_LEVEL2_MIN_TOTAL_LINES,
    DEPARTMENT_LEVEL3_MIN_COMMITS,
    DEPARTMENT_LEVEL3_MIN_TOTAL_LINES,
    PERSONAL_MIN_COMMITS,
    PERSONAL_MIN_TOTAL_LINES,
)


@dataclass(frozen=True)
class _Window:
    start_date: date
    end_date: date


def _make_period(window: _Window) -> PeriodInfo:
    return PeriodInfo(start_date=window.start_date.isoformat(), end_date=window.end_date.isoformat())


def _window_summary(session: Session, window: _Window):
    """Fetch a repo-wide summary for the given date window."""
    return get_repo_trend(session, repo_id=-1, start_date=window.start_date, end_date=window.end_date)


def _build_window_summary_block(session: Session, window: _Window) -> SummaryBlock:
    result = _window_summary(session, window)
    return SummaryBlock(period=_make_period(window), summary=result.summary)


def _build_trend_block(session: Session, window: _Window) -> TrendBlock:
    result = _window_summary(session, window)
    return TrendBlock(period=_make_period(window), data_points=result.data_points, summary=result.summary)


def _build_metrics_info(payload: dict[str, Any]) -> MetricsInfo:
    metrics = payload["metrics"]
    return MetricsInfo(
        total_lines=int(metrics["total_lines"]),
        ai_lines=int(metrics["ai_lines"]),
        human_lines=int(metrics["human_lines"]),
        ai_ratio=float(metrics["ai_ratio"]),
    )


def _build_user_item(rank: int, payload: dict[str, Any]) -> UserTopItem:
    metrics = _build_metrics_info(payload)
    department_id = payload["department_id"]
    return UserTopItem(
        rank=rank,
        user=UserInfo(
            id=payload["user_id"],
            name=payload["name"],
            git_name=payload["git_name"],
            department=DepartmentRef(
                id=department_id,
                name=payload["department_name"],
            ),
        ),
        metrics=metrics,
        qualified=bool(payload["qualified"]),
        commits_count=int(payload["metrics"]["commits_count"]),
    )


def _build_department_item(rank: int, payload: dict[str, Any]) -> DepartmentTopItem:
    metrics = _build_metrics_info(payload)
    path = payload["path"] or ""
    return DepartmentTopItem(
        rank=rank,
        department=DepartmentInfo(
            id=payload["department_id"],
            name=payload["department_name"],
            path=path,
            level=path.count("/"),
        ),
        metrics=metrics,
        qualified=bool(payload["qualified"]),
        commits_count=int(payload["metrics"]["commits_count"]),
    )


def get_ai_home_overview(session: Session) -> dict[str, Any]:
    """Build the BI home payload from today, the last seven days, and a 30-day trend window."""
    today = date.today()
    today_window = _Window(start_date=today, end_date=today)
    week_window = _Window(start_date=today - timedelta(days=6), end_date=today)
    month_window = _Window(start_date=today - timedelta(days=29), end_date=today)

    leaderboard_end_date = week_window.end_date + timedelta(days=1)

    personal_rows = get_user_bi_rankings(
        session,
        start_date=week_window.start_date,
        end_date=leaderboard_end_date,
        min_total_lines=PERSONAL_MIN_TOTAL_LINES,
        min_commits=PERSONAL_MIN_COMMITS,
    )
    department_level2_rows = get_department_bi_rankings(
        session,
        level=2,
        start_date=week_window.start_date,
        end_date=leaderboard_end_date,
        min_total_lines=DEPARTMENT_LEVEL2_MIN_TOTAL_LINES,
        min_commits=DEPARTMENT_LEVEL2_MIN_COMMITS,
    )
    department_level3_rows = get_department_bi_rankings(
        session,
        level=3,
        start_date=week_window.start_date,
        end_date=leaderboard_end_date,
        min_total_lines=DEPARTMENT_LEVEL3_MIN_TOTAL_LINES,
        min_commits=DEPARTMENT_LEVEL3_MIN_COMMITS,
    )

    skills_data = get_skills_overview(session)

    return AIHomeOverviewResponse(
        generated_at=datetime.now().isoformat(timespec="seconds"),
        today=_build_window_summary_block(session, today_window),
        last_7_days=_build_window_summary_block(session, week_window),
        trend=_build_trend_block(session, month_window),
        skills_overview=SkillsOverview(**skills_data),
        leaderboards=LeaderboardsBlock(
            personal_rules=RankingRules(
                min_total_lines=PERSONAL_MIN_TOTAL_LINES,
                min_commits=PERSONAL_MIN_COMMITS,
            ),
            department_level2_rules=RankingRules(
                min_total_lines=DEPARTMENT_LEVEL2_MIN_TOTAL_LINES,
                min_commits=DEPARTMENT_LEVEL2_MIN_COMMITS,
            ),
            department_level3_rules=RankingRules(
                min_total_lines=DEPARTMENT_LEVEL3_MIN_TOTAL_LINES,
                min_commits=DEPARTMENT_LEVEL3_MIN_COMMITS,
            ),
            personal_top3=[_build_user_item(index + 1, row) for index, row in enumerate(personal_rows[:3])],
            department_level2_top3=[
                _build_department_item(index + 1, row) for index, row in enumerate(department_level2_rows[:3])
            ],
            department_level3_top3=[
                _build_department_item(index + 1, row) for index, row in enumerate(department_level3_rows[:3])
            ],
        ),
    ).model_dump()
