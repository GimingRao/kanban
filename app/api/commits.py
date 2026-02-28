"""Commits API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.api.validators import validate_year_month
from app.domain.commits import service

router = APIRouter(prefix="/commits", tags=["commits"])


@router.get("/by-department")
def get_commits_by_department_endpoint(
    repo_id: int = Query(-1, description="仓库ID，-1表示所有仓库"),
    department_id: int = Query(..., description="部门ID，-1表示未分配部门"),
    year: int = Query(..., description="查询年份"),
    month: int = Query(..., ge=1, le=12, description="查询月份"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """按部门获取提交记录。

    返回指定月份和部门的提交记录列表，支持分页。

    返回数据包括：
    - view: 视图类型（department）
    - period: 查询周期（年月）
    - pagination: 分页信息（总数、当前页、每页数量、总页数）
    - items: 提交记录列表
    """
    # Validate year/month
    validate_year_month(year, month)
    try:
        result = service.get_commits_by_department(
            session=session,
            repo_id=repo_id,
            department_id=department_id,
            year=year,
            month=month,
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
    department_id: int | None = Query(None, description="部门ID（可选，-1表示未分配部门）"),
    year: int = Query(..., description="查询年份"),
    month: int = Query(..., ge=1, le=12, description="查询月份"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """按仓库获取提交记录。

    返回指定月份和仓库的提交记录列表，支持按部门筛选和分页。

    返回数据包括：
    - view: 视图类型（repo）
    - period: 查询周期（年月）
    - pagination: 分页信息（总数、当前页、每页数量、总页数）
    - items: 提交记录列表
    """
    # Validate year/month
    validate_year_month(year, month)
    try:
        result = service.get_commits_by_repo(
            session=session,
            repo_id=repo_id,
            department_id=department_id,
            year=year,
            month=month,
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
    year: int = Query(..., description="查询年份"),
    month: int = Query(..., ge=1, le=12, description="查询月份"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """按用户获取提交记录。

    返回指定月份和用户的提交记录列表，支持分页。

    返回数据包括：
    - view: 视图类型（user）
    - period: 查询周期（年月）
    - pagination: 分页信息（总数、当前页、每页数量、总页数）
    - items: 提交记录列表
    """
    # Validate year/month
    validate_year_month(year, month)
    try:
        result = service.get_commits_by_user(
            session=session,
            repo_id=repo_id,
            user_id=user_id,
            year=year,
            month=month,
            page=page,
            page_size=page_size,
        )
        return result.model_dump()
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc
