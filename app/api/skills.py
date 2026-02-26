"""Skills API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.domain.skills import models, service

router = APIRouter(prefix="/skills", tags=["skills"])


# ============= Skill Management Endpoints =============


@router.post("", response_model=models.SkillResponse, status_code=201)
def create_skill(
    data: models.SkillCreate,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """创建新技能。

    创建一个新的技能条目，可用于追踪和管理团队的技术能力。

    - **name**: 技能名称
    - **slug**: URL友好的唯一标识符
    - **description**: 技能描述（可选）
    - **category**: 技能分类（可选）
    - **icon**: 图标名称（可选）
    - **color**: 颜色代码（可选）
    - **display_order**: 显示顺序
    """
    try:
        return service.create_skill(session, data)
    except ValueError as exc:
        message = str(exc)
        if message == "slug_already_exists":
            raise HTTPException(status_code=400, detail="Slug already exists") from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("", response_model=models.SkillListResponse)
def list_skills(
    category: str | None = Query(None, description="按分类筛选"),
    is_active: bool | None = Query(None, description="按启用状态筛选"),
    search: str | None = Query(None, description="在名称和描述中搜索"),
    skip: int = Query(0, ge=0, description="跳过的记录数"),
    limit: int = Query(100, ge=1, le=100, description="返回的最大记录数"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取技能列表。

    支持按分类、启用状态筛选，以及关键词搜索。
    """
    return service.list_skills(
        session,
        category=category,
        is_active=is_active,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get("/categories")
def get_skill_categories(
    session: Session = Depends(get_db_session),
) -> list[str]:
    """获取所有技能分类。

    返回系统中所有已使用的技能分类列表。
    """
    return service.get_skill_categories(session)


@router.get("/{skill_id}", response_model=models.SkillResponse)
def get_skill(
    skill_id: int = Path(..., ge=1, description="技能ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取技能详情。

    根据技能ID获取完整的技能信息。
    """
    try:
        return service.get_skill(session, skill_id)
    except ValueError as exc:
        if str(exc) == "skill_not_found":
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        raise


@router.get("/{skill_id}/stats", response_model=models.SkillStatsResponse)
def get_skill_statistics(
    skill_id: int = Path(..., ge=1, description="技能ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取技能统计信息。

    返回指定技能的统计数据，包括：
    - 拥有该技能的用户数量
    - 平均熟练度
    """
    try:
        return service.get_skill_statistics(session, skill_id)
    except ValueError as exc:
        if str(exc) == "skill_not_found":
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        raise


@router.patch("/{skill_id}", response_model=models.SkillResponse)
def update_skill(
    data: models.SkillUpdate,
    skill_id: int = Path(..., ge=1, description="技能ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """更新技能信息。

    部分更新技能信息，只更新提供的字段。
    """
    try:
        return service.update_skill(session, skill_id, data)
    except ValueError as exc:
        message = str(exc)
        if message == "skill_not_found":
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        if message == "slug_already_exists":
            raise HTTPException(status_code=400, detail="Slug already exists") from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.delete("/{skill_id}")
def delete_skill(
    skill_id: int = Path(..., ge=1, description="技能ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """删除技能。

    删除指定的技能及其关联的所有用户技能关系。
    """
    try:
        service.delete_skill(session, skill_id)
    except ValueError as exc:
        if str(exc) == "skill_not_found":
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        raise

    return {"deleted": True, "id": skill_id}


# ============= User Skill Management Endpoints =============


@router.post("/users/{user_id}/skills", response_model=models.UserSkillResponse, status_code=201)
def create_user_skill(
    user_id: int = Path(..., ge=1, description="用户ID"),
    data: models.UserSkillCreate = ...,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """为用户添加技能。

    为指定用户添加一个技能，并设置熟练度和工作年限。
    """
    try:
        return service.create_user_skill(session, user_id, data)
    except ValueError as exc:
        message = str(exc)
        if message == "user_not_found":
            raise HTTPException(status_code=404, detail="User not found") from exc
        if message == "skill_not_found":
            raise HTTPException(status_code=404, detail="Skill not found") from exc
        if message == "user_skill_already_exists":
            raise HTTPException(status_code=400, detail="User skill already exists") from exc
        raise HTTPException(status_code=400, detail=message) from exc


@router.get("/users/{user_id}/skills", response_model=models.UserSkillListResponse)
def list_user_skills(
    user_id: int = Path(..., ge=1, description="用户ID"),
    min_proficiency: int | None = Query(None, ge=1, le=5, description="最低熟练度等级"),
    skip: int = Query(0, ge=0, description="跳过的记录数"),
    limit: int = Query(100, ge=1, le=100, description="返回的最大记录数"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取用户技能列表。

    返回指定用户的所有技能，包括熟练度和工作年限等信息。
    """
    return service.list_user_skills(
        session,
        user_id=user_id,
        min_proficiency=min_proficiency,
        skip=skip,
        limit=limit,
    )


@router.get("/users/{user_id}/skills/{skill_id}", response_model=models.UserSkillResponse)
def get_user_skill(
    user_id: int = Path(..., ge=1, description="用户ID"),
    skill_id: int = Path(..., ge=1, description="技能ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """获取用户技能详情。

    获取指定用户的特定技能的详细信息。
    """
    try:
        return service.get_user_skill(session, user_id, skill_id)
    except ValueError as exc:
        if str(exc) == "user_skill_not_found":
            raise HTTPException(status_code=404, detail="User skill not found") from exc
        raise


@router.patch("/users/{user_id}/skills/{skill_id}", response_model=models.UserSkillResponse)
def update_user_skill(
    data: models.UserSkillUpdate,
    user_id: int = Path(..., ge=1, description="用户ID"),
    skill_id: int = Path(..., ge=1, description="技能ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """更新用户技能信息。

    更新指定用户的特定技能的熟练度或其他信息。
    """
    try:
        return service.update_user_skill(session, user_id, skill_id, data)
    except ValueError as exc:
        if str(exc) == "user_skill_not_found":
            raise HTTPException(status_code=404, detail="User skill not found") from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/users/{user_id}/skills/{skill_id}")
def delete_user_skill(
    user_id: int = Path(..., ge=1, description="用户ID"),
    skill_id: int = Path(..., ge=1, description="技能ID"),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """删除用户技能。

    删除指定用户的特定技能。
    """
    try:
        service.delete_user_skill(session, user_id, skill_id)
    except ValueError as exc:
        if str(exc) == "user_skill_not_found":
            raise HTTPException(status_code=404, detail="User skill not found") from exc
        raise

    return {"deleted": True, "user_id": user_id, "skill_id": skill_id}
