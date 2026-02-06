from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import DailyStat, Department
from app.domain.departments import service as departments_service
from app.utils.workdays import count_workdays


def _get_department_user_ids(session: Session, department_id: int) -> list[int]:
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
    department = session.get(Department, department_id) if department_id != -1 else None
    department_name = department.name if department else "未分配部门"
    user_ids = _get_department_user_ids(session, department_id)

    start_date = date(start_year, start_month, 1)
    end_date = date(end_year + 1, 1, 1) if end_month == 12 else date(end_year, end_month + 1, 1)
    if not user_ids:
        return {
            "department_id": department_id,
            "department_name": department_name,
            "period": {"start": f"{start_year:04d}-{start_month:02d}-01", "end": f"{end_year:04d}-{end_month:02d}-01"},
            "monthly_data": [],
            "summary": {"total_added": 0, "avg_per_person": 0.0},
        }

    year_expr = func.extract("year", DailyStat.day)
    month_expr = func.extract("month", DailyStat.day)
    stmt = (
        select(
            year_expr.label("year"),
            month_expr.label("month"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_added"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits"),
            func.count(func.distinct(DailyStat.user_id)).label("active_users"),
        )
        .where(DailyStat.user_id.in_(user_ids), DailyStat.day >= start_date, DailyStat.day < end_date)
        .group_by(year_expr, month_expr)
        .order_by(year_expr.asc(), month_expr.asc())
    )
    rows = session.execute(stmt).all()

    monthly_data: list[dict[str, Any]] = []
    total_added = 0
    avg_per_person_values: list[float] = []
    for row in rows:
        y = int(row.year)
        m = int(row.month)
        added = int(row.total_added or 0)
        commits = int(row.commits or 0)
        active_users = int(row.active_users or 0)
        workdays = count_workdays(y, m)
        avg_per_person = (added / active_users) if active_users else 0.0
        total_added += added
        avg_per_person_values.append(avg_per_person)
        monthly_data.append(
            {
                "year": y,
                "month": m,
                "total_added": added,
                "commits": commits,
                "active_users": active_users,
                "workdays": workdays,
                "avg_per_person": round(avg_per_person, 2),
            }
        )

    return {
        "department_id": department_id,
        "department_name": department_name,
        "period": {"start": f"{start_year:04d}-{start_month:02d}-01", "end": f"{end_year:04d}-{end_month:02d}-01"},
        "monthly_data": monthly_data,
        "summary": {
            "total_added": total_added,
            "avg_per_person": round(sum(avg_per_person_values) / len(avg_per_person_values), 2) if avg_per_person_values else 0.0,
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
    department = session.get(Department, department_id) if department_id != -1 else None
    department_name = department.name if department else "未分配部门"
    user_ids = _get_department_user_ids(session, department_id)

    start_date = date(start_year, start_month, 1)
    end_date = date(end_year + 1, 1, 1) if end_month == 12 else date(end_year, end_month + 1, 1)
    if not user_ids:
        return {
            "department_id": department_id,
            "department_name": department_name,
            "period": {"start": f"{start_year:04d}-{start_month:02d}-01", "end": f"{end_year:04d}-{end_month:02d}-01"},
            "total_added": 0,
            "total_users": 0,
            "total_workdays": 0,
            "added_per_user_per_workday": 0.0,
        }

    stmt = select(
        func.coalesce(func.sum(DailyStat.added), 0).label("total_added"),
        func.count(func.distinct(DailyStat.user_id)).label("total_users"),
    ).where(DailyStat.user_id.in_(user_ids), DailyStat.day >= start_date, DailyStat.day < end_date)
    row = session.execute(stmt).one()
    total_added = int(row.total_added or 0)
    total_users = int(row.total_users or 0)

    total_workdays = 0
    cursor = start_date
    while cursor < end_date:
        total_workdays += count_workdays(cursor.year, cursor.month)
        cursor = date(cursor.year + 1, 1, 1) if cursor.month == 12 else date(cursor.year, cursor.month + 1, 1)

    added_per_user_per_workday = (total_added / total_users / total_workdays) if total_users and total_workdays else 0.0
    return {
        "department_id": department_id,
        "department_name": department_name,
        "period": {"start": f"{start_year:04d}-{start_month:02d}-01", "end": f"{end_year:04d}-{end_month:02d}-01"},
        "total_added": total_added,
        "total_users": total_users,
        "total_workdays": total_workdays,
        "added_per_user_per_workday": round(added_per_user_per_workday, 2),
    }


def get_department_daily_metrics(
    session: Session,
    department_id: int,
    year: int,
    month: int,
) -> dict[str, Any]:
    department = session.get(Department, department_id) if department_id != -1 else None
    department_name = department.name if department else "未分配部门"
    user_ids = _get_department_user_ids(session, department_id)
    workdays = count_workdays(year, month)
    if not user_ids:
        return {
            "department_id": department_id,
            "department_name": department_name,
            "year": year,
            "month": month,
            "total_added": 0,
            "workdays": workdays,
            "added_per_day": 0.0,
        }

    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    stmt = select(func.coalesce(func.sum(DailyStat.added), 0).label("total_added")).where(
        DailyStat.user_id.in_(user_ids),
        DailyStat.day >= start_date,
        DailyStat.day < end_date,
    )
    total_added = int(session.execute(stmt).scalar_one() or 0)
    return {
        "department_id": department_id,
        "department_name": department_name,
        "year": year,
        "month": month,
        "total_added": total_added,
        "workdays": workdays,
        "added_per_day": round((total_added / workdays) if workdays else 0.0, 2),
    }
