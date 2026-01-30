from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.core.models import Department
from app.domain.departments import metrics_service

router = APIRouter(prefix="/departments", tags=["department-metrics"])


# Pydantic Models
class MonthlyMetricData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    year: int
    month: int
    total_added: int
    total_deleted: int
    net_lines: int
    commits: int
    active_users: int
    workdays: int
    avg_per_person: float
    avg_per_person_deleted: float


class MonthlyMetricsSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total_added: int
    total_deleted: int
    avg_per_person: float
    avg_per_person_deleted: float


class PeriodInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    start: str
    end: str


class MonthlyMetricsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    department_id: int
    department_name: str
    period: PeriodInfo
    monthly_data: list[MonthlyMetricData]
    summary: MonthlyMetricsSummary


class WorkdayMetricsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    department_id: int
    department_name: str
    period: PeriodInfo
    total_added: int
    total_deleted: int
    total_users: int
    total_workdays: int
    added_per_user_per_workday: float
    deleted_per_user_per_workday: float


class DailyMetricsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    department_id: int
    department_name: str
    year: int
    month: int
    total_added: int
    total_deleted: int
    workdays: int
    added_per_day: float
    deleted_per_day: float


# Helper Functions
def _ensure_department(session: Session, department_id: int) -> None:
    """验证部门存在性。department_id=-1 表示未分配部门，不需要验证。"""
    if department_id == -1:
        return
    dept = session.get(Department, department_id)
    if dept is None:
        raise HTTPException(status_code=404, detail="Department not found")


def _validate_date_range(
    start_year: int, start_month: int, end_year: int, end_month: int
) -> None:
    """验证时间范围参数。"""
    if not (1 <= start_month <= 12):
        raise HTTPException(
            status_code=400, detail="start_month must be between 1 and 12"
        )
    if not (1 <= end_month <= 12):
        raise HTTPException(
            status_code=400, detail="end_month must be between 1 and 12"
        )
    if start_year < 2000 or start_year > 2100:
        raise HTTPException(
            status_code=400, detail="start_year must be between 2000 and 2100"
        )
    if end_year < 2000 or end_year > 2100:
        raise HTTPException(
            status_code=400, detail="end_year must be between 2000 and 2100"
        )

    # 验证起始月份不晚于结束月份
    if (start_year > end_year) or (
        start_year == end_year and start_month > end_month
    ):
        raise HTTPException(
            status_code=400,
            detail="Start date must not be later than end date",
        )


# API Endpoints
@router.get(
    "/{department_id}/metrics/monthly",
    response_model=MonthlyMetricsResponse,
)
def api_department_monthly_metrics(
    department_id: int = Path(..., ge=-1, description="部门 ID，-1 表示未分配部门"),
    start_year: int = Query(..., ge=2000, le=2100, description="起始年份"),
    start_month: int = Query(..., ge=1, le=12, description="起始月份 (1-12)"),
    end_year: int = Query(..., ge=2000, le=2100, description="结束年份"),
    end_month: int = Query(..., ge=1, le=12, description="结束月份 (1-12)"),
    session: Session = Depends(get_db_session),
) -> dict:
    """
    获取部门月度人均指标。

    返回指定部门及其子部门用户的月度代码统计，包括：
    - 每月的新增/删除代码行数
    - 活跃用户数
    - 人均指标
    - 整体汇总
    """
    _ensure_department(session, department_id)
    _validate_date_range(start_year, start_month, end_year, end_month)

    return metrics_service.get_department_monthly_metrics(
        session,
        department_id=department_id,
        start_year=start_year,
        start_month=start_month,
        end_year=end_year,
        end_month=end_month,
    )


@router.get(
    "/{department_id}/metrics/workdays",
    response_model=WorkdayMetricsResponse,
)
def api_department_workday_metrics(
    department_id: int = Path(..., ge=-1, description="部门 ID，-1 表示未分配部门"),
    start_year: int = Query(..., ge=2000, le=2100, description="起始年份"),
    start_month: int = Query(..., ge=1, le=12, description="起始月份 (1-12)"),
    end_year: int = Query(..., ge=2000, le=2100, description="结束年份"),
    end_month: int = Query(..., ge=1, le=12, description="结束月份 (1-12)"),
    session: Session = Depends(get_db_session),
) -> dict:
    """
    获取部门时间窗口内每工作日人均指标。

    返回指定部门用户在指定时间窗口内的平均每人每工作日代码增删量。
    """
    _ensure_department(session, department_id)
    _validate_date_range(start_year, start_month, end_year, end_month)

    return metrics_service.get_department_workday_metrics(
        session,
        department_id=department_id,
        start_year=start_year,
        start_month=start_month,
        end_year=end_year,
        end_month=end_month,
    )


@router.get("/{department_id}/metrics/daily", response_model=DailyMetricsResponse)
def api_department_daily_metrics(
    department_id: int = Path(..., ge=-1, description="部门 ID，-1 表示未分配部门"),
    year: int | None = Query(None, ge=2000, le=2100, description="查询年份（默认为当前年份）"),
    month: int | None = Query(None, ge=1, le=12, description="查询月份（默认为当前月份）"),
    session: Session = Depends(get_db_session),
) -> dict:
    """
    获取部门当前月份日均指标。

    返回指定部门用户在指定月份的日均新增和删除代码量。
    如果不指定 year 和 month，则使用当前年份和月份。
    """
    _ensure_department(session, department_id)

    # 默认使用当前年份和月份
    if year is None or month is None:
        today = date.today()
        year = today.year
        month = today.month

    return metrics_service.get_department_daily_metrics(
        session,
        department_id=department_id,
        year=year,
        month=month,
    )
