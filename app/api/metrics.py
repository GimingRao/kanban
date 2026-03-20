"""Metrics API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.api.validators import validate_date_range
from app.domain.metrics import service
from app.domain.metrics.models import DepartmentTrendResponse, RepoTrendResponse, UserTrendResponse

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("/departments/trend")
def get_department_trend_endpoint(
    department_id: int = Query(..., description="部门ID，-1表示未分配部门"),
    start_year: int = Query(..., description="开始年份"),
    start_month: int = Query(..., ge=1, le=12, description="开始月份"),
    end_year: int = Query(..., description="结束年份"),
    end_month: int = Query(..., ge=1, le=12, description="结束月份"),
    session: Session = Depends(get_db_session),
) -> DepartmentTrendResponse:
    """获取部门趋势数据。

    返回指定时间范围内部门的AI代码指标趋势，包括：
    - 每月代码行数（总计/AI/人工）
    - AI代码占比
    - 提交次数
    - 活跃用户数
    """
    # Validate date range
    validate_date_range(start_year, start_month, end_year, end_month)

    try:
        return service.get_department_trend(
            session=session,
            department_id=department_id,
            start_year=start_year,
            start_month=start_month,
            end_year=end_year,
            end_month=end_month,
        )
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("/repos/trend")
def get_repo_trend_endpoint(
    repo_id: int = Query(..., description="仓库ID，-1表示所有仓库"),
    start_year: int = Query(..., description="开始年份"),
    start_month: int = Query(..., ge=1, le=12, description="开始月份"),
    end_year: int = Query(..., description="结束年份"),
    end_month: int = Query(..., ge=1, le=12, description="结束月份"),
    session: Session = Depends(get_db_session),
) -> RepoTrendResponse:
    """获取仓库趋势数据。

    返回指定时间范围内仓库的AI代码指标趋势，包括：
    - 每月代码行数（总计/AI/人工）
    - AI代码占比
    - 提交次数
    - 活跃用户数
    """
    # Validate date range
    validate_date_range(start_year, start_month, end_year, end_month)

    try:
        return service.get_repo_trend(
            session=session,
            repo_id=repo_id,
            start_year=start_year,
            start_month=start_month,
            end_year=end_year,
            end_month=end_month,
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
    start_year: int = Query(..., description="开始年份"),
    start_month: int = Query(..., ge=1, le=12, description="开始月份"),
    end_year: int = Query(..., description="结束年份"),
    end_month: int = Query(..., ge=1, le=12, description="结束月份"),
    session: Session = Depends(get_db_session),
) -> UserTrendResponse:
    """获取个人按日趋势数据。"""
    validate_date_range(start_year, start_month, end_year, end_month)

    try:
        return service.get_user_trend(
            session=session,
            user_id=user_id,
            repo_id=repo_id,
            start_year=start_year,
            start_month=start_month,
            end_year=end_year,
            end_month=end_month,
        )
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            raise HTTPException(status_code=404, detail=message) from exc
        raise HTTPException(status_code=400, detail=message) from exc
