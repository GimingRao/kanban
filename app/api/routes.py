from __future__ import annotations

import json
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, get_db_session, require_admin_user
from app.api.validators import validate_real_date_range
from app.core.models import CommitStat, Department, Repo, User
from app.domain.departments import service as departments_service
from app.domain.processor.service import get_repo_daily_metrics, get_repo_totals, list_repos
from app.domain.projects import service as projects_service
from app.domain.users.profile_service import (
    get_ai_record_detail_payload,
    get_commit_detail_payload,
    get_user_profile_payload,
)
from app.domain.users import service as users_service
from app.utils import Normalizer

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


class UserAgentFlagRequest(BaseModel):
    """设置用户 Agent 标志请求。"""

    is_agent: bool


class RepoProjectUpdateRequest(BaseModel):
    """更新仓库元数据请求。"""

    project_name: str | None = None
    aliases: list[str] | None = None


class ProjectLabelsUpdateRequest(BaseModel):
    """覆盖式更新项目标签请求。"""

    labels: list[str] = []


class RepoAccessResponse(BaseModel):
    """当前用户对指定仓库 URL 的访问检查结果。"""

    accessible: bool
    repo_id: int | None = None
    repo_key: str | None = None
    normalized_repo_url: str | None = None
    reason: str | None = None
    is_admin: bool = False


def _find_repo_by_url(session: Session, normalized_repo_url: str) -> Repo | None:
    repos = session.execute(select(Repo)).scalars().all()
    for repo in repos:
        if repo.normalized_web_url == normalized_repo_url:
            return repo
        if normalized_repo_url in repo.aliases:
            return repo
    return None


def _build_repo_access_response(
    *,
    accessible: bool,
    repo: Repo | None,
    normalized_repo_url: str,
    reason: str | None = None,
    is_admin: bool = False,
) -> RepoAccessResponse:
    return RepoAccessResponse(
        accessible=accessible,
        repo_id=int(repo.id) if repo is not None and repo.id is not None else None,
        repo_key=repo.repo_key if repo is not None else None,
        normalized_repo_url=normalized_repo_url,
        reason=reason,
        is_admin=is_admin,
    )


def _check_user_repo_commit_access(session: Session, *, repo_id: int, user_id: int) -> bool:
    stmt = select(func.count(CommitStat.id)).where(
        CommitStat.repo_id == repo_id,
        CommitStat.user_id == user_id,
        CommitStat.is_deleted == False,
    )
    count = session.execute(stmt).scalar_one()
    return bool(count)


def _resolve_repo_access(session: Session, *, current_user: User, repo_url: str) -> RepoAccessResponse:
    normalized_repo_url = Normalizer.repo_url(repo_url)
    if not normalized_repo_url:
        raise HTTPException(status_code=400, detail="Invalid repo_url")

    repo = _find_repo_by_url(session, normalized_repo_url)
    if repo is None:
        return _build_repo_access_response(
            accessible=False,
            repo=None,
            normalized_repo_url=normalized_repo_url,
            reason="repo_not_found",
            is_admin=bool(getattr(current_user, "is_admin", False)),
        )

    if bool(getattr(current_user, "is_admin", False)):
        return _build_repo_access_response(
            accessible=True,
            repo=repo,
            normalized_repo_url=normalized_repo_url,
            is_admin=True,
        )

    if _check_user_repo_commit_access(session, repo_id=int(repo.id), user_id=int(current_user.id)):
        return _build_repo_access_response(
            accessible=True,
            repo=repo,
            normalized_repo_url=normalized_repo_url,
        )

    return _build_repo_access_response(
        accessible=False,
        repo=repo,
        normalized_repo_url=normalized_repo_url,
        reason="no_commit_access",
    )


@router.get("/api/v1/open-platform/repo-access")
def api_check_repo_access(
    repo_url: str = Query(..., description="仓库 web_url"),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
) -> RepoAccessResponse:
    """检查当前用户是否可访问指定仓库的 Open Platform Ignore 功能。"""
    return _resolve_repo_access(session, current_user=current_user, repo_url=repo_url)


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


@router.patch("/repos/{repo_id}")
def api_update_repo_project_name(
    payload: RepoProjectUpdateRequest,
    repo_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """更新仓库归属的项目名与别名。"""
    repo = session.get(Repo, repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repo not found")

    normalized_project_name = payload.project_name.strip() if payload.project_name else None
    repo.project_name = normalized_project_name or None

    if payload.aliases is not None:
        normalized_primary_url = Normalizer.repo_url(repo.web_url)
        normalized_aliases: list[str] = []
        seen_aliases: set[str] = set()
        for raw_alias in payload.aliases:
            normalized_alias = Normalizer.repo_url(raw_alias)
            if not normalized_alias or normalized_alias == normalized_primary_url or normalized_alias in seen_aliases:
                continue
            normalized_aliases.append(normalized_alias)
            seen_aliases.add(normalized_alias)
        repo.aliases_json = json.dumps(normalized_aliases, ensure_ascii=False)

    session.commit()
    users_service.refresh_repo_resolution_cache(session)
    session.refresh(repo)
    return {
        "id": int(repo.id),
        "name": repo.name,
        "repo_key": repo.repo_key,
        "project_name": repo.project_name,
        "web_url": repo.web_url,
        "aliases": list(repo.aliases),
    }


@router.get("/projects")
def api_list_projects(
    start_date: date | None = Query(None, description="开始日期，格式 YYYY-MM-DD"),
    end_date: date | None = Query(None, description="结束日期，格式 YYYY-MM-DD"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    exact_name: str | None = Query(None, description="精确匹配项目名"),
    keyword: str | None = Query(None, description="项目名关键字"),
    tag: str | None = Query(None, description="标签名称"),
    tags: list[str] | None = Query(None, description="多标签筛选，命中任意一个标签即可"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取项目列表及其聚合指标。"""
    if (start_date is None) != (end_date is None):
        raise HTTPException(status_code=400, detail="start_date and end_date must be provided together")
    if start_date is not None and end_date is not None:
        validate_real_date_range(start_date, end_date)

    return projects_service.list_projects_page(
        session,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
        exact_name=exact_name,
        keyword=keyword,
        tag=tag,
        tags=tags,
    )


@router.get("/projects/{project_id}/profile")
def api_project_profile(
    project_id: int = Path(..., ge=1),
    start_date: date = Query(...),
    end_date: date = Query(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    commit_page: int | None = Query(None, ge=1),
    commit_page_size: int | None = Query(None, ge=1, le=100),
    ai_page: int | None = Query(None, ge=1),
    ai_page_size: int | None = Query(None, ge=1, le=100),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取项目详情页主接口的聚合数据。"""
    validate_real_date_range(start_date, end_date)
    effective_commit_page = commit_page or page
    effective_commit_page_size = commit_page_size or page_size
    effective_ai_page = ai_page or page
    effective_ai_page_size = ai_page_size or page_size

    try:
        return projects_service.get_project_profile_payload(
            session,
            project_id=project_id,
            start_date=start_date,
            end_date=end_date,
            commit_page=effective_commit_page,
            commit_page_size=effective_commit_page_size,
            ai_page=effective_ai_page,
            ai_page_size=effective_ai_page_size,
        )
    except ValueError as exc:
        if str(exc) == "project_not_found":
            raise HTTPException(status_code=404, detail="Project not found") from exc
        raise


@router.patch("/projects/{project_id}/labels")
def api_update_project_labels(
    payload: ProjectLabelsUpdateRequest,
    project_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """覆盖式更新项目标签。"""
    try:
        result = projects_service.update_project_labels(session, project_id=project_id, labels=payload.labels)
    except ValueError as exc:
        if str(exc) == "project_not_found":
            raise HTTPException(status_code=404, detail="Project not found") from exc
        raise
    session.commit()
    return result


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
    start_date: date = Query(...),
    end_date: date = Query(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    commit_page: int | None = Query(None, ge=1),
    commit_page_size: int | None = Query(None, ge=1, le=100),
    ai_page: int | None = Query(None, ge=1),
    ai_page_size: int | None = Query(None, ge=1, le=100),
    file_path: str | None = Query(None),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取用户画像、提交和 AI 记录。"""
    validate_real_date_range(start_date, end_date)
    _ensure_repo(session, repo_id)

    effective_commit_page = commit_page or page
    effective_commit_page_size = commit_page_size or page_size
    effective_ai_page = ai_page or page
    effective_ai_page_size = ai_page_size or page_size

    try:
        return get_user_profile_payload(
            session,
            user_id=user_id,
            repo_id=repo_id,
            start_date=start_date,
            end_date=end_date,
            commit_page=effective_commit_page,
            commit_page_size=effective_commit_page_size,
            ai_page=effective_ai_page,
            ai_page_size=effective_ai_page_size,
            file_path=file_path,
        )
    except ValueError as exc:
        if str(exc) == "user_not_found":
            raise HTTPException(status_code=404, detail="User not found") from exc
        raise


@router.get("/ai-records/{record_id}")
def api_ai_record_detail(
    record_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """根据记录 ID 返回完整 AI 编辑内容。"""
    try:
        return get_ai_record_detail_payload(session, record_id=record_id)
    except ValueError as exc:
        if str(exc) == "ai_record_not_found":
            raise HTTPException(status_code=404, detail="AI record not found") from exc
        raise


@router.get("/api/v1/commits/{commit_id}/detail")
def api_commit_detail(
    commit_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_active_user),
) -> dict[str, Any]:
    """返回提交详情，包含文件级新增行与 AI 命中标记。"""
    try:
        return get_commit_detail_payload(
            session, commit_id=commit_id, current_user=current_user
        )
    except ValueError as exc:
        if str(exc) == "commit_not_found":
            raise HTTPException(status_code=404, detail="Commit not found") from exc
        raise
    except PermissionError as exc:
        if str(exc) == "forbidden":
            raise HTTPException(status_code=403, detail="Forbidden") from exc
        raise



@router.get("/departments/tree")
def api_departments_tree(
    session: Session = Depends(get_db_session),
    _: User = Depends(get_current_active_user),
) -> list[dict[str, Any]]:
    """获取部门树。"""
    return departments_service.list_departments(session)


@router.get("/departments/{department_id}/users")
def api_department_users(
    department_id: int = Path(..., ge=-1),
    search: str | None = Query(None, description="按姓名、邮箱、工号或 Git 用户名搜索"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """获取部门下的用户分页列表。"""
    if department_id != -1 and session.get(Department, department_id) is None:
        raise HTTPException(status_code=404, detail="Department not found")
    return departments_service.list_department_users_page(
        session,
        department_id,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.patch("/users/department")
def api_update_users_department(
    payload: UsersDepartmentUpdate,
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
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
    __: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """搜索有效工号候选列表。"""
    return {"items": users_service.search_worker_profiles(query=query, limit=limit)}


@router.patch("/users/{user_id}/worker-profile")
def api_bind_user_worker_profile(
    payload: WorkerProfileBindRequest,
    user_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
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


@router.patch("/users/{user_id}/agent-flag")
def api_set_user_agent_flag(
    payload: UserAgentFlagRequest,
    user_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """设置用户是否为 Agent（Agent 账号的 commit 全部计入 AI 代码）。"""
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_agent = bool(payload.is_agent)
    session.commit()
    return {
        "id": int(user.id),
        "name": user.name,
        "is_agent": bool(user.is_agent),
    }


@router.post("/departments")
def api_create_department(
    payload: DepartmentCreate,
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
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
    _: User = Depends(require_admin_user),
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
