"""Leaderboard API routes."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.api.validators import validate_bounded_date_range, validate_sort_field
from app.domain.leaderboard import service

router = APIRouter(prefix="/leaderboards", tags=["leaderboards"])


@router.get("/departments")
def get_department_leaderboard_endpoint(
    repo_id: int = Query(-1, description="仓库ID，-1表示所有仓库"),
    parent_id: int | None = Query(None, description="父部门ID"),
    level: int | None = Query(None, description="部门层级深度"),
    sort: str = Query("ai_ratio", description="排序字段"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取按日期区间聚合后的团队排行榜数据。"""
    validate_sort_field(sort, {"ai_ratio", "ai_lines", "total_lines"})
    validate_bounded_date_range(start_date, end_date)

    repo_id_param = None if repo_id == -1 else repo_id

    try:
        return service.get_department_leaderboard(
            session=session,
            repo_id=repo_id_param,
            parent_id=parent_id,
            level=level,
            sort=sort,
            start_date=start_date,
            end_date=end_date,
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
    department_id: int | None = Query(None, description="部门ID，筛选该部门及其所有子部门"),
    sort: str = Query("ai_ratio", description="排序字段"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    search: str | None = Query(None, description="兼容旧版的姓名/用户名搜索关键词"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取按日期区间聚合后的个人排行榜数据。"""
    validate_sort_field(sort, {"ai_ratio", "ai_lines", "total_lines"})
    validate_bounded_date_range(start_date, end_date)

    repo_id_param = None if repo_id == -1 else repo_id

    try:
        return service.get_user_leaderboard(
            session=session,
            repo_id=repo_id_param,
            department_id=department_id,
            sort=sort,
            start_date=start_date,
            end_date=end_date,
            search=search,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        message = str(exc)
        if message == "department_not_found":
            raise HTTPException(status_code=404, detail="Department not found") from exc
        raise HTTPException(status_code=400, detail=message) from exc
