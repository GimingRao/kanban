from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db_session, require_admin_user
from app.api.validators import validate_real_date_range
from app.core.models import User
from app.domain.ai_usage import service as ai_usage_service

router = APIRouter()


@router.get("/users/{userId}/ai-usage")
def api_user_ai_usage(
    user_id: int = Path(..., ge=1, alias="userId"),
    start_date: date = Query(...),
    end_date: date = Query(...),
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> dict:
    """获取员工在指定日期范围内的 AI 使用聚合数据。"""
    validate_real_date_range(start_date, end_date)

    try:
        result = ai_usage_service.get_user_ai_usage(
            session,
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            is_admin=bool(getattr(current_user, "is_admin", False)),
        )
    except ValueError as exc:
        if str(exc) == "user_not_found":
            raise HTTPException(status_code=404, detail="User not found") from exc
        raise
    return result


@router.get("/users/{userId}/ai-usage/sessions/{session_id}")
def api_user_ai_session_detail(
    user_id: int = Path(..., ge=1, alias="userId"),
    session_id: str = Path(...),
    start_date: date = Query(...),
    end_date: date = Query(...),
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
) -> dict:
    """获取员工在某个 AI 会话内的逐轮对话详情（仅管理员）。"""
    validate_real_date_range(start_date, end_date)

    try:
        result = ai_usage_service.get_user_ai_session_detail(
            session,
            user_id=user_id,
            session_id=session_id,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        if str(exc) == "user_not_found":
            raise HTTPException(status_code=404, detail="User not found") from exc
        raise
    return result
