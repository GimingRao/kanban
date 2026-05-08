"""Commits API routes."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session, require_admin_user
from app.api.validators import validate_bounded_date_range
from app.core.models import User
from app.domain.commits import service
from app.domain.commits.deletion_service import (
    delete_commits,
    get_deletion_log_detail,
    list_deletion_logs,
)
from app.domain.commits.models import (
    DeleteCommitsRequest,
    DeleteCommitsResult,
    DeletionLogDetail,
    DeletionLogsResponse,
)

router = APIRouter(prefix="/commits", tags=["commits"])


@router.get("/by-department")
def get_commits_by_department_endpoint(
    repo_id: int = Query(-1, description="仓库ID，-1表示所有仓库"),
    department_id: int = Query(..., description="部门ID，-1表示未分配部门"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """按日期区间获取部门提交明细。"""
    validate_bounded_date_range(start_date, end_date)

    try:
        result = service.get_commits_by_department(
            session=session,
            repo_id=repo_id,
            department_id=department_id,
            start_date=start_date,
            end_date=end_date,
            page=page,
            page_size=page_size,
        )
        return result.model_dump()
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("/by-repo")
def get_commits_by_repo_endpoint(
    repo_id: int = Query(..., description="仓库ID"),
    department_id: int | None = Query(None, description="部门ID，可选，-1表示未分配部门"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """按日期区间获取仓库提交明细。"""
    validate_bounded_date_range(start_date, end_date)

    try:
        result = service.get_commits_by_repo(
            session=session,
            repo_id=repo_id,
            department_id=department_id,
            start_date=start_date,
            end_date=end_date,
            page=page,
            page_size=page_size,
        )
        return result.model_dump()
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("/by-user")
def get_commits_by_user_endpoint(
    repo_id: int = Query(-1, description="仓库ID，-1表示所有仓库"),
    user_id: int = Query(..., description="用户ID"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """按日期区间获取个人提交明细。"""
    validate_bounded_date_range(start_date, end_date)

    try:
        result = service.get_commits_by_user(
            session=session,
            repo_id=repo_id,
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            page=page,
            page_size=page_size,
        )
        return result.model_dump()
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc


# ── Admin deletion endpoints ──────────────────────────────────


@router.post("/delete", response_model=DeleteCommitsResult)
def batch_delete_commits(
    payload: DeleteCommitsRequest,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """批量删除提交记录（仅管理员）。"""
    try:
        result = delete_commits(
            session=session,
            commit_ids=payload.commit_ids,
            reason=payload.reason,
            admin_user=current_user,
        )
        session.commit()
        return result
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        session.rollback()
        raise


@router.get("/deletion-logs", response_model=DeletionLogsResponse)
def list_deletion_logs_endpoint(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    admin_user_id: int | None = Query(None, description="操作管理员ID"),
    start_date: datetime | None = Query(None, description="开始时间"),
    end_date: datetime | None = Query(None, description="结束时间"),
    keyword: str | None = Query(None, description="删除原因关键词"),
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """查询删除记录列表（仅管理员）。"""
    return list_deletion_logs(
        session=session,
        page=page,
        page_size=page_size,
        admin_user_id=admin_user_id,
        start_date=start_date,
        end_date=end_date,
        keyword=keyword,
    )


@router.get("/deletion-logs/{submission_id}", response_model=DeletionLogDetail)
def get_deletion_log_detail_endpoint(
    submission_id: str,
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """查询单条删除记录详情（仅管理员）。"""
    detail = get_deletion_log_detail(session=session, submission_id=submission_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="删除记录不存在。")
    return detail
