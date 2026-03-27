"""Service for department snapshot reports."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.models import Department
from app.domain.reports import queries


def get_department_snapshot(
    session: Session,
    department_id: int,
    start_date: date,
    end_date: date,
    sort: str,
    limit_users: int | None,
    limit_departments: int | None,
    repo_id: int | None = None,
) -> dict[str, object]:
    """Build a snapshot payload for a department subtree."""
    department = session.get(Department, department_id)
    if department is None:
        raise ValueError("department_not_found")

    query_end_date = end_date + timedelta(days=1)

    summary = queries.get_department_summary_data(
        session=session,
        department=department,
        repo_id=repo_id,
        start_date=start_date,
        end_date=query_end_date,
    )
    department_rows = queries.get_child_department_snapshot_rows(
        session=session,
        department=department,
        repo_id=repo_id,
        start_date=start_date,
        end_date=query_end_date,
        sort=sort,
        limit=None,
    )
    user_rows = queries.get_user_snapshot_rows(
        session=session,
        department=department,
        repo_id=repo_id,
        start_date=start_date,
        end_date=query_end_date,
        sort=sort,
        limit=None,
    )
    summary["active_departments"] = len(department_rows)
    if limit_departments is not None:
        department_rows = department_rows[:limit_departments]
    if limit_users is not None:
        user_rows = user_rows[:limit_users]

    return {
        "department": {
            "id": int(department.id),
            "name": department.name,
            "path": department.path,
        },
        "period": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
        "summary": summary,
        "departments": [
            {
                "department": {
                    "id": row["department_id"],
                    "name": row["department_name"],
                    "path": row["path"],
                    "level": row["level"],
                },
                "metrics": _metrics_payload(total_lines=row["total_lines"], ai_lines=row["ai_lines"]),
            }
            for row in department_rows
        ],
        "users": [
            {
                "user": {
                    "id": row["user_id"],
                    "name": row["user_name"],
                    "git_name": row["git_name"],
                    "department": {
                        "id": row["department_id"],
                        "name": row["department_name"],
                    },
                },
                "metrics": _metrics_payload(total_lines=row["total_lines"], ai_lines=row["ai_lines"]),
            }
            for row in user_rows
        ],
        "generated_at": _now_isoformat(),
    }


def _metrics_payload(*, total_lines: int, ai_lines: int) -> dict[str, int | float]:
    return {
        "total_lines": total_lines,
        "ai_lines": ai_lines,
        "human_lines": total_lines - ai_lines,
        "ai_ratio": float(ai_lines / total_lines) if total_lines > 0 else 0.0,
    }


def _now_isoformat() -> str:
    timezone_name = get_settings().app.timezone
    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        return datetime.utcnow().isoformat() + "Z"
    return datetime.now(tz).isoformat()
