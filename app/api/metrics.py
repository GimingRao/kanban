"""Metrics API routes."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.api.validators import validate_real_date_range
from app.domain.metrics import service
from app.domain.metrics.models import (
    DepartmentTrendResponse,
    ProjectTrendResponse,
    RepoTrendResponse,
    UserTrendResponse,
)

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("/departments/trend")
def get_department_trend_endpoint(
    department_id: int = Query(..., description="部门 ID，-1 表示未分配部门"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    session: Session = Depends(get_db_session),
) -> DepartmentTrendResponse:
    """获取部门按天趋势数据。"""
    validate_real_date_range(start_date, end_date)

    try:
        return service.get_department_trend(
            session=session,
            department_id=department_id,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("/repos/trend")
def get_repo_trend_endpoint(
    repo_id: int = Query(..., description="仓库 ID，-1 表示所有仓库"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    session: Session = Depends(get_db_session),
) -> RepoTrendResponse:
    """获取仓库按天趋势数据。"""
    validate_real_date_range(start_date, end_date)

    try:
        return service.get_repo_trend(
            session=session,
            repo_id=repo_id,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("/users/trend")
def get_user_trend_endpoint(
    user_id: int = Query(..., description="用户 ID"),
    repo_id: int = Query(-1, description="仓库 ID，-1 表示所有仓库"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    session: Session = Depends(get_db_session),
) -> UserTrendResponse:
    """获取个人按天趋势数据。"""
    validate_real_date_range(start_date, end_date)

    try:
        return service.get_user_trend(
            session=session,
            user_id=user_id,
            repo_id=repo_id,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("/projects/trend")
def get_project_trend_endpoint(
    project_id: int = Query(..., description="项目 ID"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    session: Session = Depends(get_db_session),
) -> ProjectTrendResponse:
    """获取项目按天趋势数据。"""
    validate_real_date_range(start_date, end_date)

    try:
        return service.get_project_trend(
            session=session,
            project_id=project_id,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc
