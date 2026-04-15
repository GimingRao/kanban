from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.models import Department, Label, Skill, SkillStar, User


@dataclass(slots=True)
class SkillQueryResult:
    """封装 Skill 查询结果及其星标聚合信息。"""

    skill: Skill
    star_count: int
    is_starred: bool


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

    row = session.execute(stmt).one_or_none()
    if row is None:
        return None
    return SkillQueryResult(skill=row[0], star_count=int(row[1] or 0), is_starred=bool(row[2]))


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
    return (Skill.id.desc(),)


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
