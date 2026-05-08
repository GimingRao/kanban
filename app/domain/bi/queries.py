"""BI overview queries."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.models import CommitStat, DailyStat, Department, Label, Skill, SkillLabel, SkillStar, User


def _month_range_filter(column: Any, start_date: date, end_date: date) -> Any:
    """Use a left-closed, right-open time window."""
    return and_(column >= start_date, column < end_date)


def _department_level_query(session: Session, level: int) -> list[dict[str, Any]]:
    """Return departments for the requested leaderboard level."""
    dept_query = select(Department.id, Department.name, Department.path, Department.parent_id)

    if level == 2:
        dept_query = dept_query.where(func.length(Department.path) - func.length(func.replace(Department.path, "/", "")) == 2)
    elif level == 3:
        dept_query = dept_query.where(func.length(Department.path) - func.length(func.replace(Department.path, "/", "")) == 3)
    else:
        return []

    rows = session.execute(dept_query.order_by(Department.path.asc(), Department.id.asc())).all()
    return [
        {
            "department_id": int(row.id),
            "department_name": row.name,
            "path": row.path,
            "parent_id": row.parent_id,
        }
        for row in rows
    ]


def _build_metrics(total_lines: int, ai_lines: int, commits_count: int) -> dict[str, Any]:
    """Normalize core metric payload fields."""
    human_lines = max(total_lines - ai_lines, 0)
    ai_ratio = round(ai_lines / total_lines, 6) if total_lines > 0 else 0.0
    return {
        "total_lines": total_lines,
        "ai_lines": ai_lines,
        "human_lines": human_lines,
        "ai_ratio": ai_ratio,
        "commits_count": commits_count,
    }


def get_user_bi_rankings(
    session: Session,
    *,
    start_date: date,
    end_date: date,
    min_total_lines: int,
    min_commits: int,
) -> list[dict[str, Any]]:
    """Return ranked personal items for BI overview."""
    total_lines_subq = (
        select(
            DailyStat.user_id.label("user_id"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_lines"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits_count"),
        )
        .where(_month_range_filter(DailyStat.day, start_date, end_date))
        .group_by(DailyStat.user_id)
        .subquery()
    )
    ai_lines_subq = (
        select(
            CommitStat.user_id.label("user_id"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
        )
        .where(_month_range_filter(CommitStat.committed_at, start_date, end_date))
        .where(CommitStat.is_deleted == False)
        .group_by(CommitStat.user_id)
        .subquery()
    )

    stmt = (
        select(
            User.id.label("user_id"),
            User.name.label("name"),
            User.git_name.label("git_name"),
            Department.id.label("department_id"),
            Department.name.label("department_name"),
            total_lines_subq.c.total_lines,
            total_lines_subq.c.commits_count,
            ai_lines_subq.c.ai_lines,
        )
        .select_from(User)
        .outerjoin(Department, Department.id == User.department_id)
        .outerjoin(total_lines_subq, total_lines_subq.c.user_id == User.id)
        .outerjoin(ai_lines_subq, ai_lines_subq.c.user_id == User.id)
        .where(func.coalesce(total_lines_subq.c.total_lines, 0) > 0)
        .order_by(User.id.asc())
    )

    rows = session.execute(stmt).all()
    ranked_rows: list[dict[str, Any]] = []
    for row in rows:
        total_lines = int(row.total_lines or 0)
        ai_lines = int(row.ai_lines or 0)
        commits_count = int(row.commits_count or 0)
        qualified = total_lines >= min_total_lines and commits_count >= min_commits
        ranked_rows.append(
            {
                "user_id": int(row.user_id),
                "name": row.name or "Unknown",
                "git_name": row.git_name,
                "department_id": int(row.department_id) if row.department_id is not None else None,
                "department_name": row.department_name or "N/A",
                "metrics": _build_metrics(total_lines, ai_lines, commits_count),
                "qualified": qualified,
            }
        )

    qualified_rows = [row for row in ranked_rows if row["qualified"]]
    qualified_rows.sort(
        key=lambda item: (-item["metrics"]["ai_ratio"], -item["metrics"]["total_lines"], item["user_id"])
    )
    return qualified_rows


def get_department_bi_rankings(
    session: Session,
    *,
    level: int,
    start_date: date,
    end_date: date,
    min_total_lines: int,
    min_commits: int,
) -> list[dict[str, Any]]:
    """Return ranked department items for BI overview."""
    department_rows = _department_level_query(session, level)
    if not department_rows:
        return []

    dept_ids = [row["department_id"] for row in department_rows]
    target_dept = aliased(Department)
    descendant_dept = aliased(Department)

    total_lines_subq = (
        select(
            DailyStat.user_id.label("user_id"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_lines"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits_count"),
        )
        .where(_month_range_filter(DailyStat.day, start_date, end_date))
        .group_by(DailyStat.user_id)
        .subquery()
    )
    ai_lines_subq = (
        select(
            CommitStat.user_id.label("user_id"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
        )
        .where(_month_range_filter(CommitStat.committed_at, start_date, end_date))
        .where(CommitStat.is_deleted == False)
        .group_by(CommitStat.user_id)
        .subquery()
    )

    total_sum_expr = func.coalesce(func.sum(total_lines_subq.c.total_lines), 0)
    ai_sum_expr = func.coalesce(func.sum(ai_lines_subq.c.ai_lines), 0)
    commits_sum_expr = func.coalesce(func.sum(total_lines_subq.c.commits_count), 0)

    stmt = (
        select(
            target_dept.id.label("department_id"),
            target_dept.name.label("department_name"),
            target_dept.path.label("path"),
            target_dept.parent_id.label("parent_id"),
            total_sum_expr.label("total_lines"),
            ai_sum_expr.label("ai_lines"),
            commits_sum_expr.label("commits_count"),
        )
        .select_from(target_dept)
        .outerjoin(
            descendant_dept,
            or_(descendant_dept.id == target_dept.id, descendant_dept.parent_id == target_dept.id),
        )
        .outerjoin(User, User.department_id == descendant_dept.id)
        .outerjoin(total_lines_subq, total_lines_subq.c.user_id == User.id)
        .outerjoin(ai_lines_subq, ai_lines_subq.c.user_id == User.id)
        .where(target_dept.id.in_(dept_ids))
        .group_by(target_dept.id, target_dept.name, target_dept.path, target_dept.parent_id)
        .having(total_sum_expr > 0)
    )

    rows = session.execute(stmt).all()
    ranked_rows: list[dict[str, Any]] = []
    for row in rows:
        total_lines = int(row.total_lines or 0)
        ai_lines = int(row.ai_lines or 0)
        commits_count = int(row.commits_count or 0)
        qualified = total_lines >= min_total_lines and commits_count >= min_commits
        ranked_rows.append(
            {
                "department_id": int(row.department_id),
                "department_name": row.department_name,
                "path": row.path,
                "parent_id": row.parent_id,
                "metrics": _build_metrics(total_lines, ai_lines, commits_count),
                "qualified": qualified,
            }
        )

    qualified_rows = [row for row in ranked_rows if row["qualified"]]
    qualified_rows.sort(
        key=lambda item: (-item["metrics"]["ai_ratio"], -item["metrics"]["total_lines"], item["department_id"])
    )
    return qualified_rows


def get_distribution_buckets(
    rows: Iterable[dict[str, Any]],
    *,
    scope: str,
    label: str,
) -> dict[str, Any]:
    """Build fixed AI-ratio distribution buckets from ranking rows."""
    bucket_specs = [
        ("0_20", "0-20%", 0.0, 0.2),
        ("20_40", "20-40%", 0.2, 0.4),
        ("40_60", "40-60%", 0.4, 0.6),
        ("60_80", "60-80%", 0.6, 0.8),
        ("80_100", "80-100%", 0.8, 1.000001),
    ]
    buckets = [
        {
            "key": key,
            "label": bucket_label,
            "min_ratio": min_ratio,
            "max_ratio": 1.0 if max_ratio > 1 else max_ratio,
            "count": 0,
        }
        for key, bucket_label, min_ratio, max_ratio in bucket_specs
    ]
    total_entities = 0
    qualified_entities = 0

    for row in rows:
        total_entities += 1
        if row["qualified"]:
            qualified_entities += 1
        ratio = float(row["metrics"]["ai_ratio"])
        for bucket, (_, _, min_ratio, max_ratio) in zip(buckets, bucket_specs, strict=False):
            if ratio >= min_ratio and ratio < max_ratio:
                bucket["count"] += 1
                break

    return {
        "scope": scope,
        "label": label,
        "total_entities": total_entities,
        "qualified_entities": qualified_entities,
        "buckets": buckets,
    }


def get_skill_tag_composition(session: Session, *, limit: int = 4) -> dict[str, Any]:
    """Return top skill labels as overview composition data."""
    total_labeled_skills = int(
        session.execute(select(func.count(func.distinct(SkillLabel.skill_id)))).scalar() or 0
    )
    if total_labeled_skills == 0:
        return {
            "total_labeled_skills": 0,
            "top_tags": [],
        }

    rows = session.execute(
        select(Label.name.label("tag"), func.count(func.distinct(SkillLabel.skill_id)).label("count"))
        .select_from(SkillLabel)
        .join(Label, Label.id == SkillLabel.label_id)
        .group_by(Label.id, Label.name)
        .order_by(func.count(func.distinct(SkillLabel.skill_id)).desc(), Label.name.asc())
        .limit(limit)
    ).all()

    return {
        "total_labeled_skills": total_labeled_skills,
        "top_tags": [
            {
                "tag": str(row.tag),
                "count": int(row.count or 0),
                "ratio": round((int(row.count or 0) / total_labeled_skills), 6),
            }
            for row in rows
        ],
    }


def get_skills_overview(session: Session) -> dict[str, int]:
    """Return aggregated skill counts: total skills, total downloads, total stars."""
    total_skills = session.execute(select(func.count(Skill.id))).scalar() or 0
    total_downloads = session.execute(select(func.coalesce(func.sum(Skill.download_count), 0))).scalar() or 0
    total_stars = session.execute(select(func.count(SkillStar.id))).scalar() or 0
    return {
        "total_skills": int(total_skills),
        "total_downloads": int(total_downloads),
        "total_stars": int(total_stars),
    }
