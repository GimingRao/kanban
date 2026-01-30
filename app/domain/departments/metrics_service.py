from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import DailyStat, Department, User
from app.domain.departments import service as departments_service
from app.utils.workdays import count_workdays


def _get_department_user_ids(session: Session, department_id: int) -> list[int]:
    """
    获取部门及子部门的用户 ID 列表。

    Args:
        session: 数据库会话
        department_id: 部门 ID，-1 表示未分配部门的用户

    Returns:
        用户 ID 列表
    """
    users = departments_service.get_department_users(session, department_id)
    return [u["id"] for u in users]


def get_department_monthly_metrics(
    session: Session,
    department_id: int,
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
) -> dict[str, Any]:
    """
    查询部门月度人均指标。

    Args:
        session: 数据库会话
        department_id: 部门 ID，-1 表示未分配部门的用户
        start_year: 起始年份
        start_month: 起始月份 (1-12)
        end_year: 结束年份
        end_month: 结束月份 (1-12)

    Returns:
        包含月度数据和汇总的字典
    """
    # 获取部门信息
    department = session.get(Department, department_id) if department_id != -1 else None
    department_name = department.name if department else "未分配部门"

    # 获取用户 IDs
    user_ids = _get_department_user_ids(session, department_id)
    if not user_ids:
        return {
            "department_id": department_id,
            "department_name": department_name,
            "period": {
                "start": f"{start_year:04d}-{start_month:02d}-01",
                "end": f"{end_year:04d}-{end_month:02d}-01",
            },
            "monthly_data": [],
            "summary": {
                "total_added": 0,
                "total_deleted": 0,
                "avg_per_person": 0.0,
                "avg_per_person_deleted": 0.0,
            },
        }

    # 构建时间范围
    start_date = date(start_year, start_month, 1)
    # 计算结束月份的下个月第一天作为 exclusive end
    if end_month == 12:
        end_date = date(end_year + 1, 1, 1)
    else:
        end_date = date(end_year, end_month + 1, 1)

    # 按月聚合查询
    year_expr = func.extract("year", DailyStat.day)
    month_expr = func.extract("month", DailyStat.day)

    added_sum = func.coalesce(func.sum(DailyStat.added), 0)
    deleted_sum = func.coalesce(func.sum(DailyStat.deleted), 0)
    commits_sum = func.coalesce(func.sum(DailyStat.commits_count), 0)

    stmt = (
        select(
            year_expr.label("year"),
            month_expr.label("month"),
            added_sum.label("total_added"),
            deleted_sum.label("total_deleted"),
            commits_sum.label("commits"),
            func.count(func.distinct(DailyStat.user_id)).label("active_users"),
        )
        .where(
            DailyStat.user_id.in_(user_ids),
            DailyStat.day >= start_date,
            DailyStat.day < end_date,
        )
        .group_by(year_expr, month_expr)
        .order_by(year_expr.asc(), month_expr.asc())
    )

    rows = session.execute(stmt).all()

    monthly_data: list[dict[str, Any]] = []
    total_added = 0
    total_deleted = 0
    avg_per_person_values: list[float] = []
    avg_per_person_deleted_values: list[float] = []

    for row in rows:
        year = int(row.year)
        month = int(row.month)
        added = int(row.total_added or 0)
        deleted = int(row.total_deleted or 0)
        net_lines = added - deleted
        commits = int(row.commits or 0)
        active_users = int(row.active_users or 0)
        workdays = count_workdays(year, month)

        avg_per_person = (added / active_users) if active_users else 0.0
        avg_per_person_deleted = (deleted / active_users) if active_users else 0.0

        total_added += added
        total_deleted += deleted
        avg_per_person_values.append(avg_per_person)
        avg_per_person_deleted_values.append(avg_per_person_deleted)

        monthly_data.append(
            {
                "year": year,
                "month": month,
                "total_added": added,
                "total_deleted": deleted,
                "net_lines": net_lines,
                "commits": commits,
                "active_users": active_users,
                "workdays": workdays,
                "avg_per_person": round(avg_per_person, 2),
                "avg_per_person_deleted": round(avg_per_person_deleted, 2),
            }
        )

    # 计算汇总平均值
    summary_avg_per_person = (
        round(sum(avg_per_person_values) / len(avg_per_person_values), 2)
        if avg_per_person_values
        else 0.0
    )
    summary_avg_per_person_deleted = (
        round(sum(avg_per_person_deleted_values) / len(avg_per_person_deleted_values), 2)
        if avg_per_person_deleted_values
        else 0.0
    )

    return {
        "department_id": department_id,
        "department_name": department_name,
        "period": {
            "start": f"{start_year:04d}-{start_month:02d}-01",
            "end": f"{end_year:04d}-{end_month:02d}-01",
        },
        "monthly_data": monthly_data,
        "summary": {
            "total_added": total_added,
            "total_deleted": total_deleted,
            "avg_per_person": summary_avg_per_person,
            "avg_per_person_deleted": summary_avg_per_person_deleted,
        },
    }


def get_department_workday_metrics(
    session: Session,
    department_id: int,
    start_year: int,
    start_month: int,
    end_year: int,
    end_month: int,
) -> dict[str, Any]:
    """
    查询部门每工作日人均指标。

    Args:
        session: 数据库会话
        department_id: 部门 ID，-1 表示未分配部门的用户
        start_year: 起始年份
        start_month: 起始月份 (1-12)
        end_year: 结束年份
        end_month: 结束月份 (1-12)

    Returns:
        包含每工作日人均指标的字典
    """
    # 获取部门信息
    department = session.get(Department, department_id) if department_id != -1 else None
    department_name = department.name if department else "未分配部门"

    # 获取用户 IDs
    user_ids = _get_department_user_ids(session, department_id)
    if not user_ids:
        return {
            "department_id": department_id,
            "department_name": department_name,
            "period": {
                "start": f"{start_year:04d}-{start_month:02d}-01",
                "end": f"{end_year:04d}-{end_month:02d}-01",
            },
            "total_added": 0,
            "total_deleted": 0,
            "total_users": 0,
            "total_workdays": 0,
            "added_per_user_per_workday": 0.0,
            "deleted_per_user_per_workday": 0.0,
        }

    # 构建时间范围
    start_date = date(start_year, start_month, 1)
    if end_month == 12:
        end_date = date(end_year + 1, 1, 1)
    else:
        end_date = date(end_year, end_month + 1, 1)

    # 统计整个时间窗口的总量
    added_sum = func.coalesce(func.sum(DailyStat.added), 0)
    deleted_sum = func.coalesce(func.sum(DailyStat.deleted), 0)

    stmt = select(
        added_sum.label("total_added"),
        deleted_sum.label("total_deleted"),
        func.count(func.distinct(DailyStat.user_id)).label("total_users"),
    ).where(
        DailyStat.user_id.in_(user_ids),
        DailyStat.day >= start_date,
        DailyStat.day < end_date,
    )

    row = session.execute(stmt).one()
    total_added = int(row.total_added or 0)
    total_deleted = int(row.total_deleted or 0)
    total_users = int(row.total_users or 0)

    # 计算总工作日数
    total_workdays = 0
    cursor = start_date
    while cursor < end_date:
        total_workdays += count_workdays(cursor.year, cursor.month)
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)

    # 计算每人每工作日指标
    added_per_user_per_workday = (
        (total_added / total_users / total_workdays) if total_users and total_workdays else 0.0
    )
    deleted_per_user_per_workday = (
        (total_deleted / total_users / total_workdays)
        if total_users and total_workdays
        else 0.0
    )

    return {
        "department_id": department_id,
        "department_name": department_name,
        "period": {
            "start": f"{start_year:04d}-{start_month:02d}-01",
            "end": f"{end_year:04d}-{end_month:02d}-01",
        },
        "total_added": total_added,
        "total_deleted": total_deleted,
        "total_users": total_users,
        "total_workdays": total_workdays,
        "added_per_user_per_workday": round(added_per_user_per_workday, 2),
        "deleted_per_user_per_workday": round(deleted_per_user_per_workday, 2),
    }


def get_department_daily_metrics(
    session: Session,
    department_id: int,
    year: int,
    month: int,
) -> dict[str, Any]:
    """
    查询部门日均指标。

    Args:
        session: 数据库会话
        department_id: 部门 ID，-1 表示未分配部门的用户
        year: 查询年份
        month: 查询月份 (1-12)

    Returns:
        包含日均指标的字典
    """
    # 获取部门信息
    department = session.get(Department, department_id) if department_id != -1 else None
    department_name = department.name if department else "未分配部门"

    # 获取用户 IDs
    user_ids = _get_department_user_ids(session, department_id)
    if not user_ids:
        return {
            "department_id": department_id,
            "department_name": department_name,
            "year": year,
            "month": month,
            "total_added": 0,
            "total_deleted": 0,
            "workdays": count_workdays(year, month),
            "added_per_day": 0.0,
            "deleted_per_day": 0.0,
        }

    # 构建时间范围
    start_date = date(year, month, 1)
    if month == 12:
        end_date = date(year + 1, 1, 1)
    else:
        end_date = date(year, month + 1, 1)

    # 统计该月的总量
    added_sum = func.coalesce(func.sum(DailyStat.added), 0)
    deleted_sum = func.coalesce(func.sum(DailyStat.deleted), 0)

    stmt = select(
        added_sum.label("total_added"),
        deleted_sum.label("total_deleted"),
    ).where(
        DailyStat.user_id.in_(user_ids),
        DailyStat.day >= start_date,
        DailyStat.day < end_date,
    )

    row = session.execute(stmt).one()
    total_added = int(row.total_added or 0)
    total_deleted = int(row.total_deleted or 0)
    workdays = count_workdays(year, month)

    # 计算日均指标
    added_per_day = (total_added / workdays) if workdays else 0.0
    deleted_per_day = (total_deleted / workdays) if workdays else 0.0

    return {
        "department_id": department_id,
        "department_name": department_name,
        "year": year,
        "month": month,
        "total_added": total_added,
        "total_deleted": total_deleted,
        "workdays": workdays,
        "added_per_day": round(added_per_day, 2),
        "deleted_per_day": round(deleted_per_day, 2),
    }
