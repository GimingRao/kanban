"""Leaderboard API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.api.validators import validate_sort_field, validate_year_month
from app.domain.leaderboard import service

router = APIRouter(prefix="/leaderboards", tags=["leaderboards"])


@router.get("/departments")
def get_department_leaderboard_endpoint(
    repo_id: int = Query(-1, description="仓库ID，-1表示所有仓库"),
    parent_id: int | None = Query(None, description="父部门ID"),
    level: int | None = Query(None, description="部门层级深度"),
    sort: str = Query("ai_ratio", description="排序字段"),
    year: int = Query(..., description="查询年份"),
    month: int = Query(..., ge=1, le=12, description="查询月份"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取部门排行榜数据。

    返回指定月份的部门排行榜，支持按不同字段排序：
    - ai_ratio: 按AI生成代码占比排序
    - ai_lines: 按AI生成代码行数排序
    - total_lines: 按总代码行数排序
    """
    # Validate parameters
    validate_sort_field(sort, {"ai_ratio", "ai_lines", "total_lines"})
    validate_year_month(year, month)

    # Convert repo_id=-1 to None for service layer
    repo_id_param = None if repo_id == -1 else repo_id

    try:
        return service.get_department_leaderboard(
            session=session,
            repo_id=repo_id_param,
            parent_id=parent_id,
            level=level,
            sort=sort,
            year=year,
            month=month,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        message = str(exc)
        if message == "department_not_found":
            raise HTTPException(status_code=404, detail="Department not found") from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("/users")
def get_user_leaderboard_endpoint(
    repo_id: int = Query(-1, description="仓库ID，-1表示所有仓库"),
    department_id: int | None = Query(None, description="部门ID"),
    sort: str = Query("ai_ratio", description="排序字段"),
    year: int = Query(..., description="查询年份"),
    month: int = Query(..., ge=1, le=12, description="查询月份"),
    search: str | None = Query(None, description="搜索关键词"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取个人排行榜数据。

    返回指定月份的个人排行榜，支持按不同字段排序：
    - ai_ratio: 按AI生成代码占比排序
    - ai_lines: 按AI生成代码行数排序
    - total_lines: 按总代码行数排序
    """
    # Validate parameters
    validate_sort_field(sort, {"ai_ratio", "ai_lines", "total_lines"})
    validate_year_month(year, month)

    # Convert repo_id=-1 to None for service layer
    repo_id_param = None if repo_id == -1 else repo_id

    try:
        return service.get_user_leaderboard(
            session=session,
            repo_id=repo_id_param,
            department_id=department_id,
            sort=sort,
            year=year,
            month=month,
            search=search,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        message = str(exc)
        if message == "department_not_found":
            raise HTTPException(status_code=404, detail="Department not found") from exc
        raise HTTPException(status_code=400, detail=message) from exc
