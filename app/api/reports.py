"""Report API routes."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.api.validators import validate_bounded_date_range, validate_sort_field
from app.domain.reports import get_department_snapshot

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/department-snapshot")
def get_department_snapshot_endpoint(
    department_id: int = Query(..., ge=1, description="根部门 ID"),
    start_date: date = Query(..., description="开始日期，格式 YYYY-MM-DD"),
    end_date: date = Query(..., description="结束日期，格式 YYYY-MM-DD"),
    sort: str = Query("ai_ratio", description="排序字段"),
    limit_users: int | None = Query(None, ge=1, le=500, description="用户返回数量上限"),
    limit_departments: int | None = Query(None, ge=1, le=200, description="直属子部门返回数量上限"),
    repo_id: int = Query(-1, description="仓库ID，-1表示所有仓库"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取部门统计快照，包含整体汇总、直属子部门和整棵子树成员。"""
    validate_sort_field(sort, {"ai_ratio", "ai_lines", "total_lines"})
    validate_bounded_date_range(start_date, end_date)

    try:
        return get_department_snapshot(
            session=session,
            department_id=department_id,
            start_date=start_date,
            end_date=end_date,
            sort=sort,
            limit_users=limit_users,
            limit_departments=limit_departments,
            repo_id=None if repo_id == -1 else repo_id,
        )
    except ValueError as exc:
        if str(exc) == "department_not_found":
            raise HTTPException(status_code=404, detail="Department not found") from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc
