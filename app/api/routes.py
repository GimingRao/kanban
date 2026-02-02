from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.core.models import Department, Repo, User
from app.domain.departments import service as departments_service
from app.domain.processor.service import (
    get_repo_daily_metrics,
    get_repo_leaderboard,
    get_repo_monthly_metrics,
    get_repo_totals,
    get_repo_user_commits,
    list_repos,
)

router = APIRouter()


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


@router.get("/repos/{repo_id}/metrics/monthly")
def api_repo_monthly_metrics(
    repo_id: int = Path(..., ge=-1),
    months: int = Query(12, ge=1, le=36),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取仓库月度指标。

    返回按月份聚合的代码统计数据，包含AI生成代码统计：
    - ai_generated_lines: 当月AI生成的代码行数
    - ai_generated_ratio: 当月AI生成行数占比
    - human_generated_lines: 当月人工生成的代码行数
    """
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)
    return get_repo_monthly_metrics(
        session,
        repo_id=repo_id,
        months=months,
        year=year,
        month=month,
    )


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


@router.get("/repos/{repo_id}/leaderboard")
def api_repo_leaderboard(
    repo_id: int = Path(..., ge=-1),
    period: str = Query("month"),
    months: int = Query(1, ge=1, le=12),
    limit: int = Query(20, ge=1, le=100),
    sort: str = Query("net"),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    department_id: int | None = Query(None),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取仓库排行榜。

    支持的排序字段:
    - net: 按净增行数排序（默认）
    - additions: 按新增代码行数排序
    - commits_count: 按提交次数排序
    - ai_generated_lines: 按AI生成代码行数排序
    - ai_generated_ratio: 按AI生成代码占比排序
    """
    if period != "month":
        raise HTTPException(status_code=400, detail="Only period=month is supported")
    valid_sort_values = {
        "net",
        "additions",
        "commits_count",
        "per_workday",
        "ai_generated_lines",
        "ai_generated_ratio",
    }
    if sort not in valid_sort_values:
        raise HTTPException(
            status_code=400,
            detail=f"sort must be one of: {', '.join(sorted(valid_sort_values))}",
        )
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)
    return get_repo_leaderboard(
        session,
        repo_id=repo_id,
        months=months,
        limit=limit,
        sort=sort,
        year=year,
        month=month,
        department_id=department_id,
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


@router.get("/repos/{repo_id}/users/{user_id}/commits")
def api_repo_user_commits(
    repo_id: int = Path(..., ge=-1),
    user_id: int = Path(..., ge=1),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    _validate_month_anchor(year, month)
    if year is None or month is None:
        raise HTTPException(status_code=400, detail="year and month are required")
    _ensure_repo(session, repo_id)
    _ensure_user(session, user_id)
    return get_repo_user_commits(
        session,
        repo_id=repo_id,
        user_id=user_id,
        year=year,
        month=month,
        page=page,
        page_size=page_size,
    )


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
