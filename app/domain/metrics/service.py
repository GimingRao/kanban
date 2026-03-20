"""Metrics domain service."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.core.models import Department, Repo, User
from app.domain.metrics.models import (
    DataPointMetric,
    DepartmentTrendResponse,
    EntityInfo,
    PeriodInfo,
    RepoTrendResponse,
    SummaryMetrics,
    UserInfo,
    UserTrendResponse,
)
from app.domain.metrics.queries import (
    get_department_trend_data,
    get_repo_trend_data,
    get_user_trend_data,
)

UNASSIGNED_DEPARTMENT_NAME = "未分配部门"
ALL_REPOS_NAME = "所有仓库"


def _build_summary_and_points(
    trend_data: list[dict[str, Any]],
) -> tuple[list[DataPointMetric], SummaryMetrics]:
    """根据按日趋势结果构建统一的数据点和汇总指标。"""
    total_lines = sum(int(dp["total_lines"]) for dp in trend_data)
    ai_lines = sum(int(dp["ai_lines"]) for dp in trend_data)
    human_lines = total_lines - ai_lines
    ai_ratio = (ai_lines / total_lines * 100) if total_lines > 0 else 0.0
    total_commits = sum(int(dp["commits_count"]) for dp in trend_data)
    avg_active_users = (
        sum(int(dp["active_users"]) for dp in trend_data) / len(trend_data) if trend_data else 0.0
    )

    data_points = [
        DataPointMetric(
            year=int(dp["year"]),
            month=int(dp["month"]),
            day=int(dp["day"]),
            date=str(dp["date"]),
            total_lines=int(dp["total_lines"]),
            ai_lines=int(dp["ai_lines"]),
            human_lines=int(dp["human_lines"]),
            ai_ratio=round((int(dp["ai_lines"]) / int(dp["total_lines"]) * 100) if int(dp["total_lines"]) > 0 else 0.0, 2),
            commits_count=int(dp["commits_count"]),
            active_users=int(dp["active_users"]),
            workdays=int(dp["workdays"]),
        )
        for dp in trend_data
    ]

    summary = SummaryMetrics(
        total_lines=total_lines,
        ai_lines=ai_lines,
        human_lines=human_lines,
        ai_ratio=round(ai_ratio, 2),
        total_commits=total_commits,
        avg_active_users=round(avg_active_users, 2),
    )
    return data_points, summary


def get_department_trend(
    session: Session,
    department_id: int,
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
) -> DepartmentTrendResponse:
    """查询部门按日趋势统计。"""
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
    data_points, summary = _build_summary_and_points(trend_data)

    return DepartmentTrendResponse(
        entity=EntityInfo(type="department", id=department_id, name=department_name),
        period=PeriodInfo(start=f"{start_year:04d}-{start_month:02d}-01", end=f"{end_year:04d}-{end_month:02d}-01"),
        data_points=data_points,
        summary=summary,
    )


def get_repo_trend(
    session: Session,
    repo_id: int,
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
) -> RepoTrendResponse:
    """查询仓库按日趋势统计。"""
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
    data_points, summary = _build_summary_and_points(trend_data)

    return RepoTrendResponse(
        entity=EntityInfo(type="repo", id=repo_id, name=repo_name),
        period=PeriodInfo(start=f"{start_year:04d}-{start_month:02d}-01", end=f"{end_year:04d}-{end_month:02d}-01"),
        data_points=data_points,
        summary=summary,
    )


def get_user_trend(
    session: Session,
    user_id: int,
    repo_id: int,
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
) -> UserTrendResponse:
    """查询个人按日趋势统计。"""
    user = session.get(User, user_id)
    if user is None:
        raise ValueError("User not found")

    if repo_id != -1:
        repo = session.get(Repo, repo_id)
        if repo is None:
            raise ValueError(f"Repository {repo_id} not found")

    start_date = date(start_year, start_month, 1)
    end_date = date(end_year + 1, 1, 1) if end_month == 12 else date(end_year, end_month + 1, 1)
    trend_data = get_user_trend_data(session, user_id, repo_id, start_date, end_date)
    data_points, summary = _build_summary_and_points(trend_data)

    department_name = user.department.name if user.department is not None else UNASSIGNED_DEPARTMENT_NAME
    user_name = user.name or user.git_name or f"User {user.id}"
    return UserTrendResponse(
        entity=UserInfo(type="user", id=user_id, name=user_name, department_name=department_name),
        period=PeriodInfo(start=f"{start_year:04d}-{start_month:02d}-01", end=f"{end_year:04d}-{end_month:02d}-01"),
        data_points=data_points,
        summary=summary,
    )
