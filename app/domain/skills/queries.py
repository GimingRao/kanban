from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.models import Department, Label, Skill, SkillStar, SkillVisibleDepartment, User


@dataclass(slots=True)
class SkillQueryResult:
    """封装 Skill 查询结果及其星标聚合信息。"""

    skill: Skill
    star_count: int
    is_starred: bool


def _apply_skill_visibility_filter(stmt, *, current_user_department_id: int | None):
    """对 Skill 查询应用部门可见性过滤。

    可见规则：
    - Skill 未配置可见部门 → 全员可见
    - Skill 配置了可见部门 → 仅当前用户所属部门命中时可见
    """
    visible_conditions = [~Skill.visible_departments.any()]
    if current_user_department_id is not None:
        visible_conditions.append(
            Skill.visible_departments.any(
                SkillVisibleDepartment.department_id == current_user_department_id
            )
        )
    return stmt.where(or_(*visible_conditions))


def query_skills(
    session: Session,
    *,
    keyword: str | None,
    tag: str | None,
    page: int,
    page_size: int,
    current_user_id: int | None,
    starred_only: bool,
    sort: str,
    current_user_department_id: int | None = None,
) -> tuple[list[SkillQueryResult], int]:
    """查询 Skill 列表，并支持关键字、标签、星标过滤和排序。"""
    star_count_subquery = (
        select(
            SkillStar.skill_id.label("skill_id"),
            func.count(SkillStar.id).label("star_count"),
        )
        .group_by(SkillStar.skill_id)
        .subquery()
    )

    user_star_subquery = None
    if current_user_id is not None:
        user_star_subquery = (
            select(SkillStar.skill_id.label("skill_id"))
            .where(SkillStar.user_id == current_user_id)
            .subquery()
        )

    star_count_expr = func.coalesce(star_count_subquery.c.star_count, 0)
    is_starred_expr = (
        case((user_star_subquery.c.skill_id.is_not(None), True), else_=False)
        if user_star_subquery is not None
        else case((Skill.id.is_not(None), False), else_=False)
    )

    stmt = (
        select(Skill, star_count_expr.label("star_count"), is_starred_expr.label("is_starred"))
        .options(
            selectinload(Skill.labels),
            selectinload(Skill.user).selectinload(User.department),
        )
        .outerjoin(star_count_subquery, star_count_subquery.c.skill_id == Skill.id)
    )
    if user_star_subquery is not None:
        stmt = stmt.outerjoin(user_star_subquery, user_star_subquery.c.skill_id == Skill.id)

    stmt = _apply_skill_visibility_filter(stmt, current_user_department_id=current_user_department_id)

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

    if starred_only:
        if current_user_id is None:
            return [], 0
        stmt = stmt.where(user_star_subquery.c.skill_id.is_not(None))

    stmt = stmt.distinct()
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(session.execute(count_stmt).scalar_one())

    paged_stmt = stmt.order_by(*_build_skill_sort_order(sort, star_count_expr)).offset((page - 1) * page_size).limit(page_size)
    rows = session.execute(paged_stmt).all()
    return [
        SkillQueryResult(skill=row[0], star_count=int(row[1] or 0), is_starred=bool(row[2]))
        for row in rows
    ], total


def get_skill_by_id(
    session: Session,
    *,
    skill_id: int,
    current_user_id: int | None = None,
    current_user_department_id: int | None = None,
) -> SkillQueryResult | None:
    """根据主键查询单个 Skill 详情及星标信息。"""
    star_count_subquery = (
        select(
            SkillStar.skill_id.label("skill_id"),
            func.count(SkillStar.id).label("star_count"),
        )
        .group_by(SkillStar.skill_id)
        .subquery()
    )
    user_star_subquery = None
    if current_user_id is not None:
        user_star_subquery = (
            select(SkillStar.skill_id.label("skill_id"))
            .where(SkillStar.user_id == current_user_id)
            .subquery()
        )

    star_count_expr = func.coalesce(star_count_subquery.c.star_count, 0)
    is_starred_expr = (
        case((user_star_subquery.c.skill_id.is_not(None), True), else_=False)
        if user_star_subquery is not None
        else case((Skill.id.is_not(None), False), else_=False)
    )
    stmt = (
        select(Skill, star_count_expr.label("star_count"), is_starred_expr.label("is_starred"))
        .options(
            selectinload(Skill.labels),
            selectinload(Skill.user).selectinload(User.department),
        )
        .outerjoin(star_count_subquery, star_count_subquery.c.skill_id == Skill.id)
        .where(Skill.id == skill_id)
        .limit(1)
    )
    if user_star_subquery is not None:
        stmt = stmt.outerjoin(user_star_subquery, user_star_subquery.c.skill_id == Skill.id)

    stmt = _apply_skill_visibility_filter(stmt, current_user_department_id=current_user_department_id)

    row = session.execute(stmt).one_or_none()
    if row is None:
        return None
    return SkillQueryResult(skill=row[0], star_count=int(row[1] or 0), is_starred=bool(row[2]))


def get_skill_model_by_id(session: Session, *, skill_id: int) -> Skill | None:
    """根据主键查询 Skill 实体，不应用部门可见性过滤。"""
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


def get_skill_star(session: Session, *, skill_id: int, user_id: int) -> SkillStar | None:
    """查询用户是否已收藏指定 Skill。"""
    stmt = select(SkillStar).where(SkillStar.skill_id == skill_id, SkillStar.user_id == user_id).limit(1)
    return session.execute(stmt).scalar_one_or_none()


def create_skill_star(session: Session, *, skill_id: int, user_id: int) -> SkillStar:
    """创建用户对 Skill 的收藏关系。"""
    star = SkillStar(skill_id=skill_id, user_id=user_id)
    session.add(star)
    session.flush()
    return star


def delete_skill_star(session: Session, *, star: SkillStar) -> None:
    """删除用户对 Skill 的收藏关系。"""
    session.delete(star)
    session.flush()


def count_skill_stars(session: Session, *, skill_id: int) -> int:
    """统计指定 Skill 的收藏总数。"""
    stmt = select(func.count(SkillStar.id)).where(SkillStar.skill_id == skill_id)
    return int(session.execute(stmt).scalar_one())


def _build_skill_sort_order(sort: str, star_count_expr: object) -> tuple[object, ...]:
    """返回 Skills 列表支持的排序规则。"""
    if sort == "download_count":
        return (Skill.download_count.desc(), Skill.id.desc())
    if sort == "star_count":
        return (star_count_expr.desc(), Skill.id.desc())
    return (Skill.created_at.desc(),)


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


def find_visible_department_ids_by_skill_ids(session: Session, *, skill_ids: list[int]) -> dict[int, list[int]]:
    """批量查询指定 Skills 的可见部门 ID。"""
    if not skill_ids:
        return {}
    stmt = select(
        SkillVisibleDepartment.skill_id,
        SkillVisibleDepartment.department_id,
    ).where(SkillVisibleDepartment.skill_id.in_(skill_ids))
    rows = session.execute(stmt).all()
    result: dict[int, list[int]] = {}
    for skill_id, department_id in rows:
        result.setdefault(skill_id, []).append(department_id)
    return result


def set_skill_visible_departments(session: Session, *, skill_id: int, department_ids: list[int]) -> None:
    """替换指定 Skill 的可见部门集合。"""
    session.execute(delete(SkillVisibleDepartment).where(SkillVisibleDepartment.skill_id == skill_id))
    seen: set[int] = set()
    for department_id in department_ids:
        if department_id in seen:
            continue
        seen.add(department_id)
        session.add(SkillVisibleDepartment(skill_id=skill_id, department_id=department_id))
    session.flush()
