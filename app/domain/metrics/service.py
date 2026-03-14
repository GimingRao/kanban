"""Metrics domain service."""

from datetime import date

from sqlalchemy.orm import Session

from app.core.models import Department, Repo
from app.domain.metrics.models import (
    DataPointMetric,
    DepartmentTrendResponse,
    EntityInfo,
    PeriodInfo,
    RepoTrendResponse,
    SummaryMetrics,
)
from app.domain.metrics.queries import get_department_trend_data, get_repo_trend_data

UNASSIGNED_DEPARTMENT_NAME = "未分配部门"
ALL_REPOS_NAME = "所有仓库"


def get_department_trend(
    session: Session,
    department_id: int,
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
) -> DepartmentTrendResponse:
    """查询部门趋势统计。"""
    if department_id != -1:
        department = session.get(Department, department_id)
        if department is None:
            raise ValueError(f"Department {department_id} not found")
        department_name = department.name
    else:
        department_name = UNASSIGNED_DEPARTMENT_NAME

    start_date = date(start_year, start_month, 1)
    end_date = date(end_year + 1, 1, 1) if end_month == 12 else date(end_year, end_month + 1, 1)
    trend_data = get_department_trend_data(session, department_id, start_date, end_date)

    total_lines = sum(dp["total_lines"] for dp in trend_data)
    ai_lines = sum(dp["ai_lines"] for dp in trend_data)
    human_lines = total_lines - ai_lines
    ai_ratio = (ai_lines / total_lines * 100) if total_lines > 0 else 0.0
    total_commits = sum(dp["commits_count"] for dp in trend_data)
    avg_active_users = sum(dp["active_users"] for dp in trend_data) / len(trend_data) if trend_data else 0.0

    data_points = [
        DataPointMetric(
            year=dp["year"],
            month=dp["month"],
            total_lines=dp["total_lines"],
            ai_lines=dp["ai_lines"],
            human_lines=dp["human_lines"],
            ai_ratio=round((dp["ai_lines"] / dp["total_lines"] * 100) if dp["total_lines"] > 0 else 0.0, 2),
            commits_count=dp["commits_count"],
            active_users=dp["active_users"],
            workdays=dp["workdays"],
        )
        for dp in trend_data
    ]

    return DepartmentTrendResponse(
        entity=EntityInfo(type="department", id=department_id, name=department_name),
        period=PeriodInfo(start=f"{start_year:04d}-{start_month:02d}-01", end=f"{end_year:04d}-{end_month:02d}-01"),
        data_points=data_points,
        summary=SummaryMetrics(
            total_lines=total_lines,
            ai_lines=ai_lines,
            human_lines=human_lines,
            ai_ratio=round(ai_ratio, 2),
            total_commits=total_commits,
            avg_active_users=round(avg_active_users, 2),
        ),
    )


def get_repo_trend(
    session: Session,
    repo_id: int,
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
) -> RepoTrendResponse:
    """查询仓库趋势统计。"""
    if repo_id != -1:
        repo = session.get(Repo, repo_id)
        if repo is None:
            raise ValueError(f"Repository {repo_id} not found")
        repo_name = repo.name
    else:
        repo_name = ALL_REPOS_NAME

    start_date = date(start_year, start_month, 1)
    end_date = date(end_year + 1, 1, 1) if end_month == 12 else date(end_year, end_month + 1, 1)
    trend_data = get_repo_trend_data(session, repo_id, start_date, end_date)

    total_lines = sum(dp["total_lines"] for dp in trend_data)
    ai_lines = sum(dp["ai_lines"] for dp in trend_data)
    human_lines = total_lines - ai_lines
    ai_ratio = (ai_lines / total_lines * 100) if total_lines > 0 else 0.0
    total_commits = sum(dp["commits_count"] for dp in trend_data)
    avg_active_users = sum(dp["active_users"] for dp in trend_data) / len(trend_data) if trend_data else 0.0

    data_points = [
        DataPointMetric(
            year=dp["year"],
            month=dp["month"],
            total_lines=dp["total_lines"],
            ai_lines=dp["ai_lines"],
            human_lines=dp["human_lines"],
            ai_ratio=round((dp["ai_lines"] / dp["total_lines"] * 100) if dp["total_lines"] > 0 else 0.0, 2),
            commits_count=dp["commits_count"],
            active_users=dp["active_users"],
            workdays=dp["workdays"],
        )
        for dp in trend_data
    ]

    return RepoTrendResponse(
        entity=EntityInfo(type="repo", id=repo_id, name=repo_name),
        period=PeriodInfo(start=f"{start_year:04d}-{start_month:02d}-01", end=f"{end_year:04d}-{end_month:02d}-01"),
        data_points=data_points,
        summary=SummaryMetrics(
            total_lines=total_lines,
            ai_lines=ai_lines,
            human_lines=human_lines,
            ai_ratio=round(ai_ratio, 2),
            total_commits=total_commits,
            avg_active_users=round(avg_active_users, 2),
        ),
    )
