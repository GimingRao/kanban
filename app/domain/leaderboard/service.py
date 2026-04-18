"""Leaderboard domain service."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.models import Department
from app.domain.leaderboard import queries
from app.domain.leaderboard.models import (
    DepartmentInfo,
    DepartmentLeaderboardItem,
    DepartmentLeaderboardResponse,
    DepartmentRef,
    MetricsInfo,
    PaginationInfo,
    PeriodInfo,
    RulesInfo,
    UserInfo,
    UserLeaderboardItem,
    UserLeaderboardResponse,
)
from app.domain.leaderboard import rules as leaderboard_rules


def get_department_leaderboard(
    session: Session,
    repo_id: int | None,
    parent_id: int | None,
    level: int | None,
    sort: str,
    start_date: date,
    end_date: date,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """按指定日期区间获取团队排行榜数据。"""
    if parent_id is not None:
        dept = session.get(Department, parent_id)
        if dept is None:
            raise ValueError("department_not_found")

    # 查询层使用左闭右开的时间窗口，这里将包含结束日的接口语义转换为半开区间。
    query_end_date = end_date + timedelta(days=1)
    applied_rules = leaderboard_rules.get_department_rules(level)

    query_result = queries.get_department_leaderboard_data(
        session=session,
        repo_id=repo_id,
        parent_id=parent_id,
        level=level,
        sort=sort,
        start_date=start_date,
        end_date=query_end_date,
        min_total_lines=applied_rules["min_total_lines"],
        min_commits=applied_rules["min_commits"],
        page=page,
        page_size=page_size,
    )


    total = query_result["total"]
    raw_rows = query_result["rows"]
    rank_offset = (page - 1) * page_size

    items: list[DepartmentLeaderboardItem] = []
    for idx, row in enumerate(raw_rows):
        total_lines = row["total_lines"]
        ai_lines = row["ai_lines"]
        commits_count = row["commits_count"]
        ai_ratio = row["ai_ratio"] / 100 if total_lines > 0 else 0.0
        human_lines = total_lines - ai_lines
        path = row["path"]
        level_value = path.count("/") if path else 0
        qualified = leaderboard_rules.is_department_qualified(total_lines, commits_count, level)
        items.append(
            DepartmentLeaderboardItem(
                rank=rank_offset + idx + 1,
                department=DepartmentInfo(
                    id=row["department_id"],
                    name=row["department_name"],
                    path=path,
                    level=level_value,
                ),
                metrics=MetricsInfo(
                    total_lines=total_lines,
                    ai_lines=ai_lines,
                    human_lines=human_lines,
                    ai_ratio=ai_ratio,
                ),
                commits_count=commits_count,
                qualified=qualified,
            )
        )

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    response = DepartmentLeaderboardResponse(
        view="department",
        period=PeriodInfo(
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        ),
        sort=sort,
        rules=RulesInfo(**applied_rules),
        items=items,
        pagination=PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
    )
    return response.model_dump()


def get_user_leaderboard(
    session: Session,
    repo_id: int | None,
    department_id: int | None,
    sort: str,
    start_date: date,
    end_date: date,
    search: str | None,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    """按指定日期区间获取个人排行榜数据。"""
    if department_id is not None:
        dept = session.get(Department, department_id)
        if dept is None:
            raise ValueError("department_not_found")

    normalized_search = search.strip() if search is not None else None
    if normalized_search == "":
        normalized_search = None

    # 查询层使用左闭右开的时间窗口，这里将包含结束日的接口语义转换为半开区间。
    query_end_date = end_date + timedelta(days=1)

    applied_rules = leaderboard_rules.get_user_rules()

    query_result = queries.get_user_leaderboard_data(
        session=session,
        repo_id=repo_id,
        department_id=department_id,
        sort=sort,
        start_date=start_date,
        end_date=query_end_date,
        search=normalized_search,
        min_total_lines=applied_rules["min_total_lines"],
        min_commits=applied_rules["min_commits"],
        page=page,
        page_size=page_size,
    )

    total = query_result["total"]
    raw_rows = query_result["rows"]
    rank_offset = (page - 1) * page_size


    items: list[UserLeaderboardItem] = []
    for idx, row in enumerate(raw_rows):
        total_lines = row["total_lines"]
        ai_lines = row["ai_lines"]
        commits_count = row["commits_count"]
        ai_ratio = row["ai_ratio"] / 100 if total_lines > 0 else 0.0
        human_lines = total_lines - ai_lines
        qualified = leaderboard_rules.is_user_qualified(total_lines, commits_count)
        items.append(
            UserLeaderboardItem(
                rank=rank_offset + idx + 1,
                user=UserInfo(
                    id=row["user_id"],
                    name=row["name"] or "Unknown",
                    git_name=row["git_name"],
                    department=DepartmentRef(
                        id=row["dept_id"] if row["dept_id"] is not None else None,
                        name=row["dept_name"] or "N/A",
                    ),
                ),
                metrics=MetricsInfo(
                    total_lines=total_lines,
                    ai_lines=ai_lines,
                    human_lines=human_lines,
                    ai_ratio=ai_ratio,
                ),
                commits_count=commits_count,
                qualified=qualified,
            )
        )

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0
    response = UserLeaderboardResponse(
        view="user",
        period=PeriodInfo(
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        ),
        sort=sort,
        rules=RulesInfo(**applied_rules),
        items=items,
        pagination=PaginationInfo(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        ),
    )
    return response.model_dump()
