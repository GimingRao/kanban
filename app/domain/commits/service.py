"""Commits domain service."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.domain.commits import models, queries


def get_commits_by_department(
    session: Session,
    repo_id: int,
    department_id: int,
    start_date: date,
    end_date: date,
    page: int,
    page_size: int,
) -> models.CommitsResponse:
    """按指定日期区间获取部门提交明细。"""
    # 查询层使用左闭右开的时间窗口，这里将包含结束日的接口语义转换为半开区间。
    query_end_date = end_date + timedelta(days=1)

    result = queries.get_commits_by_department(
        session=session,
        repo_id=repo_id,
        department_id=department_id,
        start_date=start_date,
        end_date=query_end_date,
        page=page,
        page_size=page_size,
    )

    total = result["total"]
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return models.CommitsResponse(
        view="department",
        period=models.PeriodInfo(
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        ),
        pagination=models.PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
        items=[models.CommitItem(**item) for item in result["items"]],
    )


def get_commits_by_repo(
    session: Session,
    repo_id: int,
    department_id: int | None,
    start_date: date,
    end_date: date,
    page: int,
    page_size: int,
) -> models.CommitsResponse:
    """按指定日期区间获取仓库提交明细。"""
    # 查询层使用左闭右开的时间窗口，这里将包含结束日的接口语义转换为半开区间。
    query_end_date = end_date + timedelta(days=1)

    result = queries.get_commits_by_repo(
        session=session,
        repo_id=repo_id,
        department_id=department_id,
        start_date=start_date,
        end_date=query_end_date,
        page=page,
        page_size=page_size,
    )

    total = result["total"]
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return models.CommitsResponse(
        view="repo",
        period=models.PeriodInfo(
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        ),
        pagination=models.PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
        items=[models.CommitItem(**item) for item in result["items"]],
    )


def get_commits_by_user(
    session: Session,
    repo_id: int,
    user_id: int,
    start_date: date,
    end_date: date,
    page: int,
    page_size: int,
) -> models.CommitsResponse:
    """按指定日期区间获取个人提交明细。"""
    # 查询层使用左闭右开的时间窗口，这里将包含结束日的接口语义转换为半开区间。
    query_end_date = end_date + timedelta(days=1)

    result = queries.get_commits_by_user(
        session=session,
        repo_id=repo_id,
        user_id=user_id,
        start_date=start_date,
        end_date=query_end_date,
        page=page,
        page_size=page_size,
    )

    total = result["total"]
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return models.CommitsResponse(
        view="user",
        period=models.PeriodInfo(
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        ),
        pagination=models.PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
        items=[models.CommitItem(**item) for item in result["items"]],
    )
