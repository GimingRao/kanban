from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.models import Department, Label, Skill, User


def query_skills(
    session: Session,
    *,
    keyword: str | None,
    tag: str | None,
    page: int,
    page_size: int,
) -> tuple[list[Skill], int]:
    """查询 Skill 列表，并支持关键字、标签和分页过滤。"""
    stmt = select(Skill).options(
        selectinload(Skill.labels),
        selectinload(Skill.user).selectinload(User.department),
    )

    normalized_keyword = (keyword or "").strip().lower()
    if normalized_keyword:
        like_pattern = f"%{normalized_keyword}%"
        stmt = stmt.where(
            or_(
                func.lower(Skill.name).like(like_pattern),
                func.lower(Skill.description).like(like_pattern),
                Skill.labels.any(func.lower(Label.name).like(like_pattern)),
            )
        )

    normalized_tag = (tag or "").strip()
    if normalized_tag:
        stmt = stmt.join(Skill.labels).where(Label.name == normalized_tag)

    stmt = stmt.distinct()
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(session.execute(count_stmt).scalar_one())

    paged_stmt = stmt.order_by(Skill.id.desc()).offset((page - 1) * page_size).limit(page_size)
    return list(session.execute(paged_stmt).scalars()), total


def get_skill_by_id(session: Session, *, skill_id: int) -> Skill | None:
    """根据主键查询单个 Skill 详情。"""
    stmt = (
        select(Skill)
        .options(
            selectinload(Skill.labels),
            selectinload(Skill.user).selectinload(User.department),
        )
        .where(Skill.id == skill_id)
        .limit(1)
    )
    return session.execute(stmt).scalar_one_or_none()


def get_skill_by_name(session: Session, *, name: str) -> Skill | None:
    """根据名称查询单个 Skill 详情。"""
    stmt = (
        select(Skill)
        .options(
            selectinload(Skill.labels),
            selectinload(Skill.user).selectinload(User.department),
        )
        .where(Skill.name == name)
        .limit(1)
    )
    return session.execute(stmt).scalar_one_or_none()


def find_labels_by_names(session: Session, *, names: list[str]) -> list[Label]:
    """根据名称列表查询已存在的标签。"""
    if not names:
        return []
    stmt = select(Label).where(Label.name.in_(names))
    return list(session.execute(stmt).scalars())


def find_departments_by_ids(session: Session, *, department_ids: list[int]) -> list[Department]:
    """根据部门主键列表批量查询部门实体。"""
    if not department_ids:
        return []
    stmt = select(Department).where(Department.id.in_(department_ids))
    return list(session.execute(stmt).scalars())
