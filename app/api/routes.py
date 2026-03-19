from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.core.models import AICodeRecord, CommitStat, Department, Repo, User
from app.domain.departments import service as departments_service
from app.domain.processor.service import get_repo_daily_metrics, get_repo_totals, list_repos
from app.domain.users import service as users_service

router = APIRouter()

AI_DIFF_PREVIEW_MAX_CHARS = 500
UNASSIGNED_DEPARTMENT_NAME = "未分配部门"


class DepartmentCreate(BaseModel):
    """部门创建请求。"""

    name: str
    parent_id: int | None = None


class UsersDepartmentUpdate(BaseModel):
    """批量用户部门更新请求。"""

    user_ids: list[int]
    department_id: int | None = None


class WorkerProfileBindRequest(BaseModel):
    """用户绑定工号请求。"""

    worker_id: str


def _ensure_repo(session: Session, repo_id: int) -> None:
    """校验仓库存在，-1 代表全部仓库。"""
    if repo_id == -1:
        return
    repo = session.get(Repo, repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repo not found")


def _validate_month_anchor(year: int | None, month: int | None) -> None:
    """要求 year 与 month 成对传入。"""
    if (year is None) != (month is None):
        raise HTTPException(status_code=400, detail="year and month must be provided together")


def _resolve_period(year: int | None, month: int | None) -> tuple[int, int, date, date]:
    """解析统计窗口并返回右开区间。"""
    if year is None or month is None:
        today = date.today()
        year = today.year
        month = today.month

    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return year, month, start_date, end_date


@router.get("/repos")
def api_list_repos(session: Session = Depends(get_db_session)) -> list[dict[str, Any]]:
    """获取仓库列表。"""
    return list_repos(session)


@router.get("/repos/{repo_id}/metrics/daily")
def api_repo_daily_metrics(
    repo_id: int = Path(..., ge=-1),
    months: int = Query(1, ge=1, le=12),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取仓库日趋势指标。"""
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)
    return get_repo_daily_metrics(session, repo_id=repo_id, months=months, year=year, month=month)


@router.get("/repos/{repo_id}/totals")
def api_repo_totals(
    repo_id: int = Path(..., ge=-1),
    period: str = Query("month"),
    months: int = Query(1, ge=1, le=12),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取仓库总量指标。"""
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
    """获取用户画像、提交和 AI 记录。"""
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)

    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    query_year, query_month, start_date, end_date = _resolve_period(year, month)
    offset = (page - 1) * page_size
    commit_repo_filter = True if repo_id == -1 else CommitStat.repo_id == repo_id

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
        .order_by(AICodeRecord.timestamp.desc())
        .offset(offset)
        .limit(page_size)
    )
    ai_items = []
    for row in session.execute(ai_records_stmt).all():
        diff_content = row.diff_content or ""
        ai_items.append(
            {
                "id": int(row.id),
                "event_id": row.event_id,
                "ai_tool": row.ai_tool,
                "timestamp": row.timestamp,
                "file_path": row.file_path,
                "status": row.status,
                "lines_added_total": int(row.lines_added_total or 0),
                "diff_preview": diff_content[:AI_DIFF_PREVIEW_MAX_CHARS],
                "diff_truncated": len(diff_content) > AI_DIFF_PREVIEW_MAX_CHARS,
            }
        )

    commits_stmt = (
        select(
            CommitStat.id,
            CommitStat.commit_url,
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
    recent_commits = []
    for row in session.execute(commits_stmt).all():
        additions = int(row.additions or 0)
        ai_lines = int(row.ai_generated_lines or 0)
        recent_commits.append(
            {
                "id": int(row.id),
                "commit_url": row.commit_url,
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

    department = user.department
    total_pages = (total_commits + page_size - 1) // page_size if total_commits > 0 else 0
    ai_total_pages = (total_ai_records + page_size - 1) // page_size if total_ai_records > 0 else 0
    return {
        "repo_id": repo_id,
        "user": {
            "id": int(user.id),
            "name": user.name or user.git_name,
            "git_name": user.git_name,
            "department": {
                "id": int(department.id) if department is not None else None,
                "name": department.name if department is not None else UNASSIGNED_DEPARTMENT_NAME,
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
        "recent_commits": recent_commits,
        "ai_records_pagination": {
            "total": total_ai_records,
            "page": page,
            "page_size": page_size,
            "total_pages": ai_total_pages,
        },
        "recent_ai_records": ai_items,
    }


@router.get("/departments/tree")
def api_departments_tree(session: Session = Depends(get_db_session)) -> list[dict[str, Any]]:
    """获取部门树。"""
    return departments_service.list_departments(session)


@router.get("/departments/{department_id}/users")
def api_department_users(
    department_id: int = Path(..., ge=-1),
    session: Session = Depends(get_db_session),
) -> list[dict[str, Any]]:
    """获取部门下的用户列表。"""
    if department_id != -1 and session.get(Department, department_id) is None:
        raise HTTPException(status_code=404, detail="Department not found")
    return departments_service.get_department_users(session, department_id)


@router.patch("/users/department")
def api_update_users_department(
    payload: UsersDepartmentUpdate,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """批量更新用户所属部门。"""
    if not payload.user_ids:
        raise HTTPException(status_code=400, detail="user_ids is required")
    if payload.department_id is not None and session.get(Department, payload.department_id) is None:
        raise HTTPException(status_code=404, detail="Department not found")

    stmt = update(User).where(User.id.in_(payload.user_ids)).values(department_id=payload.department_id)
    result = session.execute(stmt)
    session.commit()
    return {"updated": int(result.rowcount or 0)}


@router.get("/worker-profiles")
def api_search_worker_profiles(
    query: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    _: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """搜索有效工号候选列表。"""
    return {"items": users_service.search_worker_profiles(query=query, limit=limit)}


@router.patch("/users/{user_id}/worker-profile")
def api_bind_user_worker_profile(
    payload: WorkerProfileBindRequest,
    user_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """为用户绑定工号并回填目录资料。"""
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        user = users_service.bind_user_worker_profile(session, user=user, worker_id=payload.worker_id)
    except ValueError as exc:
        message = str(exc)
        if message == "invalid_worker_id":
            raise HTTPException(
                status_code=400,
                detail="worker_id must be a 6-digit number or a numeric value starting with 9",
            ) from exc
        if message == "worker_id_not_found":
            raise HTTPException(status_code=404, detail="worker_id not found") from exc
        if message == "worker_id_already_exists":
            raise HTTPException(status_code=400, detail="worker_id already exists") from exc
        raise
    session.commit()
    return {
        "id": int(user.id),
        "git_name": user.git_name,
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
    """创建部门。"""
    try:
        return departments_service.create_department(session, name=payload.name, parent_id=payload.parent_id)
    except ValueError as exc:
        if str(exc) == "parent_not_found":
            raise HTTPException(status_code=404, detail="Parent department not found") from exc
        raise


@router.delete("/departments/{department_id}")
def api_delete_department(
    department_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """删除部门。"""
    try:
        departments_service.delete_department(session, department_id)
    except ValueError as exc:
        message = str(exc)
        if message == "department_not_found":
            raise HTTPException(status_code=404, detail="Department not found") from exc
        if message == "department_has_children":
            raise HTTPException(status_code=400, detail="Department has child nodes") from exc
        if message == "department_has_users":
            raise HTTPException(status_code=400, detail="Department has users") from exc
        raise
    return {"deleted": True, "id": department_id}
