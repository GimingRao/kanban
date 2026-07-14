from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import case, delete, func, literal, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.core.models import Department, Label, Skill, SkillStar, SkillVisibleDepartment, User


@dataclass(slots=True)
class SkillQueryResult:
    """封装 Skill 查询结果及其星标聚合信息。"""

    skill: Skill
    star_count: int
    is_starred: bool


@dataclass(slots=True)
class SkillRankingResult:
    """封装 Skill 排行榜聚合结果。"""

    id: int
    name: str
    skill_count: int
    download_count: int
    star_count: int


def _department_level_expr(department_path) -> object:
    """返回与 AI Ratio 页面一致的部门层级识别表达式。"""
    return func.length(department_path) - func.length(func.replace(department_path, "/", ""))


def _apply_skill_visibility_filter(stmt, *, current_user_department_path: str | None, is_admin: bool = False):
    """对 Skill 查询应用部门可见性过滤（向下继承）。

    可见规则：
    - Skill 未配置可见部门 → 全员可见
    - Skill 配置了可见部门 → 配置部门自身及其所有后代部门的用户可见
      （判断依据：用户部门 path 以任一可见部门 path 为前缀）
    - 管理员（is_admin=True）→ 无视可见性限制，可以看到所有 Skill
    """
    if is_admin:
        return stmt
    visible_conditions = [~Skill.visible_departments.any()]
    if current_user_department_path:
        visible_dept = aliased(Department)
        # 可见部门 path 作为前缀，判断用户 path 是否以其开头（含自身与所有后代部门）
        visible_dept_path = (
            select(visible_dept.path)
            .where(visible_dept.id == SkillVisibleDepartment.department_id)
            .scalar_subquery()
        )
        visible_conditions.append(
            Skill.visible_departments.any(
                literal(current_user_department_path).like(visible_dept_path.concat("%"))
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
    current_user_department_path: str | None = None,
    is_admin: bool = False,
    owner_user_id: int | None = None,
    owner_department_id: int | None = None,
    owner_department_level: int | None = None,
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

    stmt = _apply_skill_visibility_filter(stmt, current_user_department_path=current_user_department_path, is_admin=is_admin)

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

    if owner_user_id is not None:
        stmt = stmt.where(Skill.user_id == owner_user_id)

    if owner_department_id is not None:
        dept_scope_subquery = _department_direct_scope_subquery(owner_department_id, owner_department_level)
        stmt = stmt.join(User, User.id == Skill.user_id).where(User.department_id.in_(dept_scope_subquery))

    stmt = stmt.distinct()
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(session.execute(count_stmt).scalar_one())

    paged_stmt = stmt.order_by(*_build_skill_sort_order(sort, star_count_expr)).offset((page - 1) * page_size).limit(page_size)
    rows = session.execute(paged_stmt).all()
    return [
        SkillQueryResult(skill=row[0], star_count=int(row[1] or 0), is_starred=bool(row[2]))
        for row in rows
    ], total


def query_skill_rankings(
    session: Session,
    *,
    scope: str,
    metric: str,
    page: int,
    page_size: int,
) -> tuple[list[SkillRankingResult], int]:
    """查询全局 Skill 排行榜，不应用当前用户可见性过滤。"""
    if scope == "user":
        stmt = _build_user_ranking_stmt()
    elif scope == "department_l2":
        stmt = _build_department_ranking_stmt(level=2)
    elif scope == "department_l3":
        stmt = _build_department_ranking_stmt(level=3)
    else:
        return [], 0

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(session.execute(count_stmt).scalar_one())

    metric_column = getattr(stmt.selected_columns, metric)
    paged_stmt = stmt.order_by(metric_column.desc(), stmt.selected_columns.id.desc()).offset((page - 1) * page_size).limit(page_size)
    rows = session.execute(paged_stmt).all()
    return [
        SkillRankingResult(
            id=int(row.id),
            name=row.name or "Unknown",
            skill_count=int(row.skill_count or 0),
            download_count=int(row.download_count or 0),
            star_count=int(row.star_count or 0),
        )
        for row in rows
    ], total


def _build_user_ranking_stmt():
    star_count_subquery = _star_count_by_skill_subquery()
    skill_count_expr = func.count(Skill.id)
    download_count_expr = func.coalesce(func.sum(Skill.download_count), 0)
    star_count_expr = func.coalesce(func.sum(star_count_subquery.c.star_count), 0)
    return (
        select(
            User.id.label("id"),
            User.name.label("name"),
            skill_count_expr.label("skill_count"),
            download_count_expr.label("download_count"),
            star_count_expr.label("star_count"),
        )
        .select_from(User)
        .join(Skill, Skill.user_id == User.id)
        .outerjoin(star_count_subquery, star_count_subquery.c.skill_id == Skill.id)
        .group_by(User.id, User.name)
        .having(skill_count_expr > 0)
    )


def _build_department_ranking_stmt(*, level: int):
    target_dept = aliased(Department)
    descendant_dept = aliased(Department)
    star_count_subquery = _star_count_by_skill_subquery()
    skill_count_expr = func.count(Skill.id)
    download_count_expr = func.coalesce(func.sum(Skill.download_count), 0)
    star_count_expr = func.coalesce(func.sum(star_count_subquery.c.star_count), 0)
    return (
        select(
            target_dept.id.label("id"),
            target_dept.name.label("name"),
            skill_count_expr.label("skill_count"),
            download_count_expr.label("download_count"),
            star_count_expr.label("star_count"),
        )
        .select_from(target_dept)
        .outerjoin(
            descendant_dept,
            or_(descendant_dept.id == target_dept.id, descendant_dept.parent_id == target_dept.id),
        )
        .outerjoin(User, User.department_id == descendant_dept.id)
        .outerjoin(Skill, Skill.user_id == User.id)
        .outerjoin(star_count_subquery, star_count_subquery.c.skill_id == Skill.id)
        .where(_department_level_expr(target_dept.path) == level)
        .group_by(target_dept.id, target_dept.name)
        .having(skill_count_expr > 0)
    )


def _star_count_by_skill_subquery():
    return (
        select(
            SkillStar.skill_id.label("skill_id"),
            func.count(SkillStar.id).label("star_count"),
        )
        .group_by(SkillStar.skill_id)
        .subquery()
    )


def _department_direct_scope_subquery(department_id: int, level: int | None):
    stmt = select(Department.id).where(or_(Department.id == department_id, Department.parent_id == department_id))
    if level in {2, 3}:
        target_department = aliased(Department)
        stmt = stmt.where(
            select(target_department.id)
            .where(target_department.id == department_id)
            .where(_department_level_expr(target_department.path) == level)
            .exists()
        )
    return stmt


def get_skill_by_id(
    session: Session,
    *,
    skill_id: int,
    current_user_id: int | None = None,
    current_user_department_path: str | None = None,
    is_admin: bool = False,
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

    stmt = _apply_skill_visibility_filter(stmt, current_user_department_path=current_user_department_path, is_admin=is_admin)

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
