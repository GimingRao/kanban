"""Commits API routes."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.api.validators import validate_bounded_date_range
from app.domain.commits import service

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
