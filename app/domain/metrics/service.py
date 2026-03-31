"""Metrics domain service."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.models import Department, Repo, User
from app.domain.metrics.models import (
    DataPointMetric,
    DepartmentTrendResponse,
    EntityInfo,
    PeriodInfo,
    ProjectTrendResponse,
    RepoTrendResponse,
    SummaryMetrics,
    UserInfo,
    UserTrendResponse,
)
from app.domain.metrics.queries import (
    get_department_trend_data,
    get_project_trend_data,
    get_repo_trend_data,
    get_user_trend_data,
)
from app.domain.projects.service import get_project_summary_by_id

UNASSIGNED_DEPARTMENT_NAME = "未分配部门"
ALL_REPOS_NAME = "所有仓库"


def _build_summary_and_points(
    trend_data: list[dict[str, Any]],
) -> tuple[list[DataPointMetric], SummaryMetrics]:
    """基于按天结果构建趋势点与汇总指标，默认按百分比返回 AI 占比。"""
    return _build_summary_and_points_internal(trend_data, ratio_as_fraction=False)


def _build_summary_and_points_internal(
    trend_data: list[dict[str, Any]],
    *,
    ratio_as_fraction: bool,
) -> tuple[list[DataPointMetric], SummaryMetrics]:
    """基于按天结果构建趋势点与汇总指标，并支持切换 AI 占比表示方式。"""
    total_lines = sum(int(dp["total_lines"]) for dp in trend_data)
    ai_lines = sum(int(dp["ai_lines"]) for dp in trend_data)
    human_lines = total_lines - ai_lines
    ai_ratio_raw = (ai_lines / total_lines) if total_lines > 0 else 0.0
    total_commits = sum(int(dp["commits_count"]) for dp in trend_data)
    avg_active_users = (
        sum(int(dp["active_users"]) for dp in trend_data) / len(trend_data) if trend_data else 0.0
    )

    data_points: list[DataPointMetric] = []
    for dp in trend_data:
        point_ratio_raw = (int(dp["ai_lines"]) / int(dp["total_lines"])) if int(dp["total_lines"]) > 0 else 0.0
        point_ratio = round(point_ratio_raw, 4) if ratio_as_fraction else round(point_ratio_raw * 100, 2)
        data_points.append(
            DataPointMetric(
                year=int(dp["year"]),
                month=int(dp["month"]),
                day=int(dp["day"]),
                date=str(dp["date"]),
                total_lines=int(dp["total_lines"]),
                ai_lines=int(dp["ai_lines"]),
                human_lines=int(dp["human_lines"]),
                ai_ratio=point_ratio,
                commits_count=int(dp["commits_count"]),
                active_users=int(dp["active_users"]),
                workdays=int(dp["workdays"]),
            )
        )

    summary = SummaryMetrics(
        total_lines=total_lines,
        ai_lines=ai_lines,
        human_lines=human_lines,
        ai_ratio=round(ai_ratio_raw, 4) if ratio_as_fraction else round(ai_ratio_raw * 100, 2),
        total_commits=total_commits,
        avg_active_users=round(avg_active_users, 2),
    )
    return data_points, summary


def get_department_trend(
    session: Session,
    department_id: int,
    start_date: date,
    end_date: date,
) -> DepartmentTrendResponse:
    """查询部门按天趋势统计。"""
    if department_id != -1:
        department = session.get(Department, department_id)
        if department is None:
            raise ValueError(f"Department {department_id} not found")
        department_name = department.name
    else:
        department_name = UNASSIGNED_DEPARTMENT_NAME

    query_end_date = end_date + timedelta(days=1)
    trend_data = get_department_trend_data(session, department_id, start_date, query_end_date)
    data_points, summary = _build_summary_and_points(trend_data)

    return DepartmentTrendResponse(
        entity=EntityInfo(type="department", id=department_id, name=department_name),
        period=PeriodInfo(start=start_date.isoformat(), end=end_date.isoformat()),
        data_points=data_points,
        summary=summary,
    )


def get_repo_trend(
    session: Session,
    repo_id: int,
    start_date: date,
    end_date: date,
) -> RepoTrendResponse:
    """查询仓库按天趋势统计。"""
    if repo_id != -1:
        repo = session.get(Repo, repo_id)
        if repo is None:
            raise ValueError(f"Repository {repo_id} not found")
        repo_name = repo.name
    else:
        repo_name = ALL_REPOS_NAME

    query_end_date = end_date + timedelta(days=1)
    trend_data = get_repo_trend_data(session, repo_id, start_date, query_end_date)
    data_points, summary = _build_summary_and_points(trend_data)

    return RepoTrendResponse(
        entity=EntityInfo(type="repo", id=repo_id, name=repo_name),
        period=PeriodInfo(start=start_date.isoformat(), end=end_date.isoformat()),
        data_points=data_points,
        summary=summary,
    )


def get_user_trend(
    session: Session,
    user_id: int,
    repo_id: int,
    start_date: date,
    end_date: date,
) -> UserTrendResponse:
    """查询个人按天趋势统计。"""
    user = session.get(User, user_id)
    if user is None:
        raise ValueError("User not found")

    if repo_id != -1:
        repo = session.get(Repo, repo_id)
        if repo is None:
            raise ValueError(f"Repository {repo_id} not found")

    query_end_date = end_date + timedelta(days=1)
    trend_data = get_user_trend_data(session, user_id, repo_id, start_date, query_end_date)
    data_points, summary = _build_summary_and_points(trend_data)

    department_name = user.department.name if user.department is not None else UNASSIGNED_DEPARTMENT_NAME
    user_name = user.name or user.git_name or f"User {user.id}"
    return UserTrendResponse(
        entity=UserInfo(type="user", id=user_id, name=user_name, department_name=department_name),
        period=PeriodInfo(start=start_date.isoformat(), end=end_date.isoformat()),
        data_points=data_points,
        summary=summary,
    )


def get_project_trend(
    session: Session,
    project_id: int,
    start_date: date,
    end_date: date,
) -> ProjectTrendResponse:
    """查询项目按天趋势统计。"""
    try:
        project = get_project_summary_by_id(session, project_id)
    except ValueError as exc:
        raise ValueError(f"Project {project_id} not found") from exc

    query_end_date = end_date + timedelta(days=1)
    trend_data = get_project_trend_data(session, project_id, start_date, query_end_date)
    data_points, summary = _build_summary_and_points_internal(trend_data, ratio_as_fraction=True)

    return ProjectTrendResponse(
        entity=EntityInfo(type="project", id=project_id, name=project["name"]),
        period=PeriodInfo(start=start_date.isoformat(), end=end_date.isoformat()),
        data_points=data_points,
        summary=summary,
    )
