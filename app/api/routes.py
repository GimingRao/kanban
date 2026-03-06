from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.core.models import AICodeRecord, CommitStat, Department, Repo, User
from app.domain.departments import service as departments_service
from app.domain.processor.service import (
    get_repo_daily_metrics,
    get_repo_totals,
    list_repos,
)

router = APIRouter()

AI_DIFF_PREVIEW_MAX_CHARS = 500


def _ensure_repo(session: Session, repo_id: int) -> None:
    # repo_id=-1 is a sentinel meaning "all repos".
    if repo_id == -1:
        return
    repo = session.get(Repo, repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repo not found")


def _validate_month_anchor(year: int | None, month: int | None) -> None:
    # Require both year and month together to avoid ambiguous windows.
    if (year is None) != (month is None):
        raise HTTPException(
            status_code=400, detail="year and month must be provided together"
        )


def _ensure_user(session: Session, gitlab_user_id: int) -> None:
    stmt = select(User.id).where(User.gitlab_user_id == gitlab_user_id).limit(1)
    exists = session.execute(stmt).first()
    if not exists:
        raise HTTPException(status_code=404, detail="User not found")


class UserUpdate(BaseModel):
    name: str | None = None
    email: str | None = None
    department_id: int | None = None
    worker_id: str | None = None


class DepartmentCreate(BaseModel):
    name: str
    parent_id: int | None = None


class UsersDepartmentUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=False)

    user_ids: list[int]
    department_id: int | None = None

    @field_validator("user_ids", mode="before")
    @classmethod
    def parse_user_ids(cls, v):
        if isinstance(v, list):
            return [int(item) if isinstance(item, str) else item for item in v]
        return v

    @field_validator("department_id", mode="before")
    @classmethod
    def parse_department_id(cls, v):
        if v is not None and isinstance(v, str):
            return int(v)
        return v


@router.get("/repos")
def api_list_repos(session: Session = Depends(get_db_session)) -> list[dict[str, Any]]:
    return list_repos(session)


@router.get("/repos/{repo_id}/metrics/daily")
def api_repo_daily_metrics(
    repo_id: int = Path(..., ge=-1),
    months: int = Query(1, ge=1, le=12),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取仓库日度指标。

    返回按日期聚合的代码统计数据，包含AI生成代码统计：
    - ai_generated_lines: 当日AI生成的代码行数
    - ai_generated_ratio: 当日AI生成行数占比
    - human_generated_lines: 当日人工生成的代码行数
    """
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)
    return get_repo_daily_metrics(
        session,
        repo_id=repo_id,
        months=months,
        year=year,
        month=month,
    )


@router.get("/repos/{repo_id}/totals")
def api_repo_totals(
    repo_id: int = Path(..., ge=-1),
    period: str = Query("month"),
    months: int = Query(1, ge=1, le=12),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    if period != "month":
        raise HTTPException(status_code=400, detail="Only period=month is supported")
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)
    return get_repo_totals(session, repo_id=repo_id, months=months, year=year, month=month)


@router.get("/repos/{repo_id}/users/{user_id}/profile")
def api_user_profile(
    repo_id: int = Path(..., ge=-1),
    user_id: int = Path(..., ge=1),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)

    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if year is None or month is None:
        today = date.today()
        query_year = today.year
        query_month = today.month
    else:
        query_year = year
        query_month = month

    start_date = date(query_year, query_month, 1)
    if query_month == 12:
        end_date = date(query_year + 1, 1, 1)
    else:
        end_date = date(query_year, query_month + 1, 1)

    commit_repo_filter = True if repo_id == -1 else CommitStat.repo_id == repo_id
    ai_repo_filter = True if repo_id == -1 else AICodeRecord.repo_id == repo_id
    offset = (page - 1) * page_size

    total_stmt = (
        select(
            func.count(CommitStat.id),
            func.coalesce(func.sum(CommitStat.additions), 0),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0),
        )
        .where(CommitStat.user_id == user_id)
        .where(CommitStat.committed_at >= start_date)
        .where(CommitStat.committed_at < end_date)
        .where(commit_repo_filter)
    )
    total_commits, total_additions, total_ai_lines = session.execute(total_stmt).one()
    total_commits = int(total_commits or 0)
    total_additions = int(total_additions or 0)
    total_ai_lines = int(total_ai_lines or 0)
    total_human_lines = max(total_additions - total_ai_lines, 0)
    ai_ratio = round(total_ai_lines / total_additions * 100, 2) if total_additions > 0 else 0.0

    ai_total_stmt = (
        select(func.count(AICodeRecord.id))
        .where(AICodeRecord.user_id == user_id)
        .where(AICodeRecord.timestamp >= start_date)
        .where(AICodeRecord.timestamp < end_date)
        .where(ai_repo_filter)
    )
    total_ai_records = int(session.execute(ai_total_stmt).scalar() or 0)

    ai_records_stmt = (
        select(
            AICodeRecord.id,
            AICodeRecord.event_id,
            AICodeRecord.ai_tool,
            AICodeRecord.timestamp,
            AICodeRecord.file_path,
            AICodeRecord.status,
            AICodeRecord.lines_added_total,
            AICodeRecord.diff_content,
        )
        .where(AICodeRecord.user_id == user_id)
        .where(AICodeRecord.timestamp >= start_date)
        .where(AICodeRecord.timestamp < end_date)
        .where(ai_repo_filter)
        .order_by(AICodeRecord.timestamp.desc())
        .offset(offset)
        .limit(page_size)
    )
    ai_rows = session.execute(ai_records_stmt).all()

    ai_items: list[dict[str, Any]] = []
    for row in ai_rows:
        diff_content = row.diff_content or ""
        diff_preview = diff_content[:AI_DIFF_PREVIEW_MAX_CHARS]
        ai_items.append(
            {
                "id": int(row.id),
                "event_id": row.event_id,
                "ai_tool": row.ai_tool,
                "timestamp": row.timestamp,
                "file_path": row.file_path,
                "status": row.status,
                "lines_added_total": int(row.lines_added_total or 0),
                "diff_preview": diff_preview,
                "diff_truncated": len(diff_content) > AI_DIFF_PREVIEW_MAX_CHARS,
            }
        )

    ai_total_pages = (total_ai_records + page_size - 1) // page_size if total_ai_records > 0 else 0

    commits_stmt = (
        select(
            CommitStat.id,
            CommitStat.commit_sha,
            CommitStat.message,
            CommitStat.committed_at,
            CommitStat.additions,
            CommitStat.files_changed,
            CommitStat.ai_generated_lines,
            Repo.id.label("repo_id"),
            Repo.name.label("repo_name"),
            Repo.web_url.label("repo_web_url"),
        )
        .join(Repo, CommitStat.repo_id == Repo.id)
        .where(CommitStat.user_id == user_id)
        .where(CommitStat.committed_at >= start_date)
        .where(CommitStat.committed_at < end_date)
        .where(commit_repo_filter)
        .order_by(CommitStat.committed_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    rows = session.execute(commits_stmt).all()

    items: list[dict[str, Any]] = []
    for row in rows:
        additions = int(row.additions or 0)
        ai_lines = int(row.ai_generated_lines or 0)
        items.append(
            {
                "id": int(row.id),
                "commit_sha": row.commit_sha,
                "committed_at": row.committed_at,
                "additions": additions,
                "deletions": 0,
                "files_changed": int(row.files_changed or 0),
                "message": row.message or "",
                "ai_lines": ai_lines,
                "human_lines": max(additions - ai_lines, 0),
                "ai_ratio": round(ai_lines / additions * 100, 2) if additions > 0 else 0.0,
                "repo_id": int(row.repo_id),
                "repo_name": row.repo_name,
                "repo_web_url": row.repo_web_url,
            }
        )

    total_pages = (total_commits + page_size - 1) // page_size if total_commits > 0 else 0

    department = user.department
    return {
        "repo_id": repo_id,
        "user": {
            "id": int(user.id),
            "name": user.name or user.username,
            "username": user.username,
            "department": {
                "id": int(department.id) if department is not None else None,
                "name": department.name if department is not None else "未分配部门",
            },
        },
        "period": f"{query_year}-{query_month:02d}",
        "summary": {
            "commits": total_commits,
            "total_lines": total_additions,
            "ai_lines": total_ai_lines,
            "human_lines": total_human_lines,
            "ai_ratio": ai_ratio,
        },
        "pagination": {
            "total": total_commits,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        },
        "recent_commits": items,
        "ai_records_pagination": {
            "total": total_ai_records,
            "page": page,
            "page_size": page_size,
            "total_pages": ai_total_pages,
        },
        "recent_ai_records": ai_items,
    }


@router.get("/departments/tree")
def api_departments_tree(
    session: Session = Depends(get_db_session),
) -> list[dict[str, Any]]:
    return departments_service.list_departments(session)


@router.get("/departments/{department_id}/users")
def api_department_users(
    department_id: int = Path(..., ge=-1),
    session: Session = Depends(get_db_session),
) -> list[dict[str, Any]]:
    if department_id == -1:
        return departments_service.get_department_users(session, department_id)
    department = session.get(Department, department_id)
    if department is None:
        raise HTTPException(status_code=404, detail="Department not found")
    return departments_service.get_department_users(session, department_id)


@router.patch("/users/department")
def api_update_users_department(
    payload: UsersDepartmentUpdate,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    if not payload.user_ids:
        raise HTTPException(status_code=400, detail="user_ids is required")

    if payload.department_id is not None:
        department = session.get(Department, payload.department_id)
        if department is None:
            raise HTTPException(status_code=404, detail="Department not found")

    stmt = (
        update(User)
        .where(User.id.in_(payload.user_ids))
        .values(department_id=payload.department_id)
    )
    result = session.execute(stmt)
    session.commit()

    return {"updated": int(result.rowcount or 0)}


@router.patch("/users/{user_id}")
def api_update_user(
    payload: UserUpdate,
    user_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if hasattr(payload, "model_dump"):
        updates = payload.model_dump(exclude_unset=True)
    else:
        updates = payload.dict(exclude_unset=True)

    if "department_id" in updates and updates["department_id"] is not None:
        department = session.get(Department, updates["department_id"])
        if department is None:
            raise HTTPException(status_code=404, detail="Department not found")

    # Validate worker_id uniqueness
    if "worker_id" in updates:
        worker_id_value = updates["worker_id"]
        # Convert empty string to None
        if worker_id_value == "":
            updates["worker_id"] = None
        elif worker_id_value is not None:
            # Check if worker_id is already used by another user
            stmt = select(User.id).where(
                User.worker_id == worker_id_value, User.id != user_id
            )
            existing_user = session.execute(stmt).first()
            if existing_user is not None:
                raise HTTPException(
                    status_code=400, detail="worker_id already exists"
                )

    for key, value in updates.items():
        setattr(user, key, value)

    session.commit()

    return {
        "id": int(user.id),
        "gitlab_user_id": int(user.gitlab_user_id),
        "username": user.username,
        "name": user.name,
        "email": user.email,
        "department_id": user.department_id,
        "worker_id": user.worker_id,
    }


@router.post("/departments")
def api_create_department(
    payload: DepartmentCreate,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        return departments_service.create_department(
            session, name=payload.name, parent_id=payload.parent_id
        )
    except ValueError as exc:
        if str(exc) == "parent_not_found":
            raise HTTPException(status_code=404, detail="Parent department not found")
        raise


@router.delete("/departments/{department_id}")
def api_delete_department(
    department_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        departments_service.delete_department(session, department_id)
    except ValueError as exc:
        message = str(exc)
        if message == "department_not_found":
            raise HTTPException(status_code=404, detail="Department not found")
        if message == "department_has_children":
            raise HTTPException(status_code=400, detail="Department has child nodes")
        if message == "department_has_users":
            raise HTTPException(status_code=400, detail="Department has users")
        raise
    return {"deleted": True, "id": department_id}
