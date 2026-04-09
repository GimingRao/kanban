from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, get_db_session, require_admin_user
from app.api.errors import raise_api_error
from app.core.models import User
from app.domain.labels import create_label, delete_label, list_labels_payload, rename_label

router = APIRouter(prefix="/api/v1/labels", tags=["labels"])


class LabelCreateRequest(BaseModel):
    name: str


class LabelUpdateRequest(BaseModel):
    name: str


@router.get("")
def get_labels(
    keyword: str | None = Query(None, description="标签名称关键字"),
    session: Session = Depends(get_db_session),
    _: User = Depends(get_current_active_user),
) -> dict[str, Any]:
    """返回标签列表及引用统计。"""
    return list_labels_payload(session, keyword=keyword)


@router.post("")
def create_label_endpoint(
    payload: LabelCreateRequest,
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """创建标签。"""
    try:
        result = create_label(session, name=payload.name)
    except ValueError as exc:
        if str(exc) == "label_name_required":
            raise_api_error(status_code=400, code="LABEL_NAME_REQUIRED", message="标签名称不能为空。")
        if str(exc) == "label_name_already_exists":
            raise_api_error(status_code=409, code="LABEL_NAME_ALREADY_EXISTS", message="标签名称已存在。")
        raise
    session.commit()
    return result


@router.patch("/{label_id}")
def update_label_endpoint(
    payload: LabelUpdateRequest,
    label_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """重命名标签。"""
    try:
        result = rename_label(session, label_id=label_id, name=payload.name)
    except ValueError as exc:
        if str(exc) == "label_not_found":
            raise_api_error(status_code=404, code="LABEL_NOT_FOUND", message="标签不存在。")
        if str(exc) == "label_name_required":
            raise_api_error(status_code=400, code="LABEL_NAME_REQUIRED", message="标签名称不能为空。")
        if str(exc) == "label_name_already_exists":
            raise_api_error(status_code=409, code="LABEL_NAME_ALREADY_EXISTS", message="标签名称已存在。")
        raise
    session.commit()
    return result


@router.delete("/{label_id}")
def delete_label_endpoint(
    label_id: int = Path(..., ge=1),
    session: Session = Depends(get_db_session),
    _: User = Depends(require_admin_user),
) -> dict[str, Any]:
    """删除标签。"""
    try:
        delete_label(session, label_id=label_id)
    except ValueError as exc:
        if str(exc) == "label_not_found":
            raise_api_error(status_code=404, code="LABEL_NOT_FOUND", message="标签不存在。")
        if str(exc) == "label_in_use":
            raise_api_error(status_code=409, code="LABEL_IN_USE", message="标签已被引用，无法删除。")
        raise
    session.commit()
    return {"deleted": True, "id": label_id}
