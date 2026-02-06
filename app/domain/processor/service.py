from __future__ import annotations

import logging
from datetime import date
import hashlib
from typing import Any

from sqlalchemy import and_, desc, func, literal, select
from sqlalchemy.orm import Session

from app.core.models import CommitStat, DailyStat, Department, Repo, User
from app.domain.ai_code_matching import batch_match_and_mark_ai_lines
from app.domain.departments.service import get_subdepartment_ids
from app.utils.workdays import count_workdays

logger = logging.getLogger(__name__)


def _is_global_repo(repo_id: int) -> bool:
    return repo_id == -1


def process_commit_stats(session: Session, stats: list[dict[str, Any]]) -> None:
    daily_cache: dict[tuple[int, int, date], DailyStat] = {}
    seen_shas: set[str] = set()
    seen_repo_fingerprints: set[tuple[int, str]] = set()
    new_commits_with_diffs: list[tuple[CommitStat, str]] = []
    skipped_duplicate_in_batch = 0
    skipped_existing_in_db = 0
    skipped_fingerprint_in_batch = 0
    skipped_fingerprint_in_db = 0
    inserted_commits = 0

    for item in stats:
        commit_sha = item["commit_sha"]
        repo_id = item["repo_id"]
        patch_fingerprint = (item.get("patch_fingerprint") or "").strip()
        if not patch_fingerprint:
            # 兼容旧调用方未提供 patch_fingerprint 的场景。
            patch_fingerprint = hashlib.sha256(
                f"legacy-sha|{repo_id}|{commit_sha}".encode("utf-8")
            ).hexdigest()

        if commit_sha in seen_shas:
            skipped_duplicate_in_batch += 1
            continue
        batch_fingerprint_key = (repo_id, patch_fingerprint)
        if batch_fingerprint_key in seen_repo_fingerprints:
            skipped_fingerprint_in_batch += 1
            continue

        seen_shas.add(commit_sha)
        seen_repo_fingerprints.add(batch_fingerprint_key)

        sha_exists_stmt = select(CommitStat.id).where(CommitStat.commit_sha == commit_sha)
        if session.execute(sha_exists_stmt).first():
            skipped_existing_in_db += 1
            continue
        fingerprint_exists_stmt = select(CommitStat.id).where(
            and_(
                CommitStat.repo_id == repo_id,
                CommitStat.patch_fingerprint == patch_fingerprint,
            )
        )
        if session.execute(fingerprint_exists_stmt).first():
            skipped_fingerprint_in_db += 1
            continue

        commit = CommitStat(
            repo_id=item["repo_id"],
            user_id=item["user_id"],
            commit_sha=item["commit_sha"],
            patch_fingerprint=patch_fingerprint,
            committed_at=item["committed_at"],
            additions=item["additions"],
            files_changed=item["files_changed"],
            message=item.get("message"),
        )
        session.add(commit)
        session.flush()
        inserted_commits += 1

        diff_content = item.get("diff", "")
        if diff_content:
            new_commits_with_diffs.append((commit, diff_content))

        day_value = item["committed_at"].date()
        cache_key = (item["repo_id"], item["user_id"], day_value)
        daily = daily_cache.get(cache_key)
        if not daily:
            stmt = select(DailyStat).where(
                DailyStat.repo_id == item["repo_id"],
                DailyStat.user_id == item["user_id"],
                DailyStat.day == day_value,
            )
            daily = session.execute(stmt).scalars().first()
            if not daily:
                daily = DailyStat(
                    repo_id=item["repo_id"],
                    user_id=item["user_id"],
                    day=day_value,
                    added=0,
                    commits_count=0,
                )
                session.add(daily)
            daily_cache[cache_key] = daily

        daily.added += item["additions"]
        daily.commits_count += 1

    logger.info(
        "process_commit_stats finished input=%s inserted=%s skipped_existing_sha=%s skipped_batch_sha=%s skipped_existing_patch=%s skipped_batch_patch=%s",
        len(stats),
        inserted_commits,
        skipped_existing_in_db,
        skipped_duplicate_in_batch,
        skipped_fingerprint_in_db,
        skipped_fingerprint_in_batch,
    )

    if not new_commits_with_diffs:
        return

    try:
        match_results = batch_match_and_mark_ai_lines(
            session, new_commits_with_diffs, days_window=30
        )
        for commit, _ in new_commits_with_diffs:
            if commit.id in match_results:
                commit.ai_generated_lines = match_results[commit.id]
    except Exception as exc:
        logger.error("AI code matching failed: %s", exc, exc_info=True)


def get_monthly_avg(
    session: Session,
    repo_id: int,
    user_id: int,
    year: int,
    month: int,
) -> dict[str, float]:
    start_day = date(year, month, 1)
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)

    stmt = select(func.coalesce(func.sum(DailyStat.added), 0)).where(
        DailyStat.repo_id == repo_id,
        DailyStat.user_id == user_id,
        DailyStat.day >= start_day,
        DailyStat.day < next_month,
    )
    total_added = session.execute(stmt).scalar_one()

    workdays = count_workdays(year, month)
    if workdays == 0:
        return {"avg_added": 0.0, "avg_deleted": 0.0}
    return {"avg_added": float(total_added) / workdays, "avg_deleted": 0.0}


def _start_of_month(day: date) -> date:
    return date(day.year, day.month, 1)


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta
    new_year = total // 12
    new_month = total % 12 + 1
    return new_year, new_month


def _month_window(
    months: int,
    anchor_year: int | None = None,
    anchor_month: int | None = None,
) -> tuple[date, date]:
    if anchor_year and anchor_month:
        end_year, end_month = _shift_month(anchor_year, anchor_month, 1)
        end = date(end_year, end_month, 1)
    else:
        today = date.today()
        end = _start_of_month(today)
        end_year, end_month = _shift_month(end.year, end.month, 1)
        end = date(end_year, end_month, 1)
    start_year, start_month = _shift_month(end.year, end.month, -months)
    start = date(start_year, start_month, 1)
    return start, end


def _sum_workdays_in_window(start: date, end: date) -> int:
    total = 0
    cursor = start
    while cursor < end:
        total += count_workdays(cursor.year, cursor.month)
        next_year, next_month = _shift_month(cursor.year, cursor.month, 1)
        cursor = date(next_year, next_month, 1)
    return total


def _build_ai_lines_map_by_day(
    session: Session,
    *,
    start: date,
    end: date,
    repo_id: int,
) -> dict[date, int]:
    where_clauses = [CommitStat.committed_at >= start, CommitStat.committed_at < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(CommitStat.repo_id == repo_id)
    stmt = (
        select(
            func.date(CommitStat.committed_at).label("commit_date"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
        )
        .where(*where_clauses)
        .group_by(func.date(CommitStat.committed_at))
    )
    rows = session.execute(stmt).all()
    return {row.commit_date: int(row.ai_lines) for row in rows}


def _build_ai_lines_map_by_month(
    session: Session,
    *,
    start: date,
    end: date,
    repo_id: int,
) -> dict[tuple[int, int], int]:
    where_clauses = [CommitStat.committed_at >= start, CommitStat.committed_at < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(CommitStat.repo_id == repo_id)
    year_expr = func.extract("year", CommitStat.committed_at)
    month_expr = func.extract("month", CommitStat.committed_at)
    stmt = (
        select(
            year_expr.label("year"),
            month_expr.label("month"),
            func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
        )
        .where(*where_clauses)
        .group_by(year_expr, month_expr)
    )
    rows = session.execute(stmt).all()
    return {(int(row.year), int(row.month)): int(row.ai_lines) for row in rows}


def get_repo_daily_metrics(
    session: Session,
    repo_id: int,
    months: int = 1,
    year: int | None = None,
    month: int | None = None,
) -> dict[str, Any]:
    start, end = _month_window(months, anchor_year=year, anchor_month=month)

    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

    stmt = (
        select(
            DailyStat.day.label("day"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_added"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits"),
        )
        .where(*where_clauses)
        .group_by(DailyStat.day)
        .order_by(DailyStat.day.asc())
    )
    rows = session.execute(stmt).all()
    ai_lines_map = _build_ai_lines_map_by_day(session, start=start, end=end, repo_id=repo_id)

    series: list[dict[str, Any]] = []
    for row in rows:
        day = row.day
        total_added = int(row.total_added or 0)
        ai_generated_lines = ai_lines_map.get(day, 0)
        ai_generated_ratio = round(ai_generated_lines / total_added, 2) if total_added > 0 else 0.0
        series.append(
            {
                "day": day.isoformat(),
                "added": total_added,
                "commits_count": int(row.commits or 0),
                "ai_generated_lines": ai_generated_lines,
                "ai_generated_ratio": ai_generated_ratio,
                "human_generated_lines": total_added - ai_generated_lines,
            }
        )

    return {"repo_id": repo_id, "period": "daily", "months": months, "series": series}


def list_repos(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(
        select(Repo.id, Repo.name, Repo.repo_key, Repo.web_url).order_by(Repo.name.asc())
    ).all()
    return [
        {"id": row.id, "name": row.name, "repo_key": row.repo_key, "web_url": row.web_url}
        for row in rows
    ]


def get_repo_totals(
    session: Session,
    repo_id: int,
    months: int = 1,
    year: int | None = None,
    month: int | None = None,
) -> dict[str, Any]:
    start, end = _month_window(months, anchor_year=year, anchor_month=month)
    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

    stmt = (
        select(
            func.coalesce(func.sum(DailyStat.added), 0).label("total_added"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits"),
            func.count(func.distinct(User.gitlab_user_id)).label("active_users"),
        )
        .join(User, User.id == DailyStat.user_id)
        .where(*where_clauses)
    )
    row = session.execute(stmt).one()
    return {
        "repo_id": repo_id,
        "period": "month",
        "months": months,
        "total_added": int(row.total_added or 0),
        "commits": int(row.commits or 0),
        "active_users": int(row.active_users or 0),
    }


def get_repo_leaderboard(
    session: Session,
    repo_id: int,
    months: int = 1,
    limit: int = 20,
    sort: str = "additions",
    year: int | None = None,
    month: int | None = None,
    department_id: int | None = None,
) -> dict[str, Any]:
    start, end = _month_window(months, anchor_year=year, anchor_month=month)
    total_workdays = _sum_workdays_in_window(start, end)

    added_sum = func.coalesce(func.sum(DailyStat.added), 0)
    commits_sum = func.coalesce(func.sum(DailyStat.commits_count), 0)
    per_workday_expr = added_sum / literal(float(total_workdays)) if total_workdays else added_sum

    requires_post_sort = sort in ("ai_generated_lines", "ai_generated_ratio")
    order_expr = {
        "additions": added_sum,
        "commits_count": commits_sum,
        "per_workday": per_workday_expr,
    }.get(sort, added_sum)

    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)
    if department_id is not None:
        if department_id == -1:
            where_clauses.append(User.department_id.is_(None))
        else:
            sub_ids = get_subdepartment_ids(session, department_id)
            if sub_ids:
                where_clauses.append(User.department_id.in_(sub_ids))
            else:
                where_clauses.append(User.id == -1)

    query_limit = None if requires_post_sort else limit
    stmt = (
        select(
            User.gitlab_user_id.label("user_key"),
            func.max(User.name).label("name"),
            func.max(User.username).label("username"),
            added_sum.label("lines_added"),
            commits_sum.label("commits"),
            func.max(User.department_id).label("department_id"),
            func.max(Department.name).label("department_name"),
        )
        .join(DailyStat, DailyStat.user_id == User.id)
        .outerjoin(Department, Department.id == User.department_id)
        .where(*where_clauses)
        .group_by(User.gitlab_user_id)
        .order_by(desc(order_expr), desc(added_sum))
        .limit(query_limit)
    )
    rows = session.execute(stmt).all()

    ai_lines_map: dict[int, int] = {}
    user_ids = [int(row.user_key) for row in rows]
    if user_ids:
        ai_where = [
            CommitStat.committed_at >= start,
            CommitStat.committed_at < end,
            User.gitlab_user_id.in_(user_ids),
        ]
        if not _is_global_repo(repo_id):
            ai_where.append(CommitStat.repo_id == repo_id)
        ai_stmt = (
            select(
                User.gitlab_user_id,
                func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
            )
            .join(User, User.id == CommitStat.user_id)
            .where(*ai_where)
            .group_by(User.gitlab_user_id)
        )
        ai_rows = session.execute(ai_stmt).all()
        ai_lines_map = {int(row.gitlab_user_id): int(row.ai_lines) for row in ai_rows}

    items: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        lines_added = int(row.lines_added or 0)
        ai_generated_lines = ai_lines_map.get(int(row.user_key), 0)
        ai_generated_ratio = round(ai_generated_lines / lines_added, 2) if lines_added > 0 else 0.0
        items.append(
            {
                "rank": idx,
                "user_id": int(row.user_key),
                "name": row.name or row.username or f"user-{row.user_key}",
                "username": row.username,
                "commits": int(row.commits or 0),
                "lines_added": lines_added,
                "workdays": total_workdays,
                "added_per_workday": round((lines_added / total_workdays) if total_workdays else 0.0, 2),
                "department_id": int(row.department_id) if row.department_id else None,
                "department_name": row.department_name,
                "ai_generated_lines": ai_generated_lines,
                "ai_generated_ratio": ai_generated_ratio,
                "human_generated_lines": lines_added - ai_generated_lines,
            }
        )

    if requires_post_sort:
        if sort == "ai_generated_lines":
            items.sort(key=lambda x: x["ai_generated_lines"], reverse=True)
        else:
            items.sort(key=lambda x: x["ai_generated_ratio"], reverse=True)
        items = items[:limit]
        for idx, item in enumerate(items, start=1):
            item["rank"] = idx

    return {
        "repo_id": repo_id,
        "period": "month",
        "months": months,
        "sort": sort,
        "workdays": total_workdays,
        "items": items,
    }


def get_repo_monthly_metrics(
    session: Session,
    repo_id: int,
    months: int = 12,
    year: int | None = None,
    month: int | None = None,
) -> dict[str, Any]:
    start, end = _month_window(months, anchor_year=year, anchor_month=month)
    year_expr = func.extract("year", DailyStat.day)
    month_expr = func.extract("month", DailyStat.day)
    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

    stmt = (
        select(
            year_expr.label("year"),
            month_expr.label("month"),
            func.coalesce(func.sum(DailyStat.added), 0).label("total_added"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits"),
            func.count(func.distinct(User.gitlab_user_id)).label("active_users"),
        )
        .join(User, User.id == DailyStat.user_id)
        .where(*where_clauses)
        .group_by(year_expr, month_expr)
        .order_by(year_expr.asc(), month_expr.asc())
    )
    rows = session.execute(stmt).all()
    ai_lines_map = _build_ai_lines_map_by_month(session, start=start, end=end, repo_id=repo_id)

    series: list[dict[str, Any]] = []
    avg_per_person_values: list[float] = []
    avg_per_day_values: list[float] = []
    for row in rows:
        y = int(row.year)
        m = int(row.month)
        total_added = int(row.total_added or 0)
        commits = int(row.commits or 0)
        active_users = int(row.active_users or 0)
        workdays = count_workdays(y, m)
        avg_per_person = (total_added / active_users) if active_users else 0.0
        avg_per_day = (total_added / workdays) if workdays else 0.0
        avg_per_person_values.append(avg_per_person)
        avg_per_day_values.append(avg_per_day)

        ai_generated_lines = ai_lines_map.get((y, m), 0)
        ai_generated_ratio = round(ai_generated_lines / total_added, 2) if total_added > 0 else 0.0
        series.append(
            {
                "month": f"{y:04d}-{m:02d}",
                "total_added": total_added,
                "commits": commits,
                "active_users": active_users,
                "workdays": workdays,
                "avg_per_person": round(avg_per_person, 2),
                "avg_per_day": round(avg_per_day, 2),
                "ai_generated_lines": ai_generated_lines,
                "ai_generated_ratio": ai_generated_ratio,
                "human_generated_lines": total_added - ai_generated_lines,
            }
        )

    summary = {
        "avg_per_person": round(sum(avg_per_person_values) / len(avg_per_person_values), 2)
        if avg_per_person_values
        else 0.0,
        "avg_per_day": round(sum(avg_per_day_values) / len(avg_per_day_values), 2)
        if avg_per_day_values
        else 0.0,
    }
    return {"repo_id": repo_id, "months": months, "series": series, "summary": summary}


def get_repo_user_commits(
    session: Session,
    repo_id: int,
    user_id: int,
    year: int,
    month: int,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    start, end = _month_window(1, anchor_year=year, anchor_month=month)
    safe_page = max(page, 1)
    safe_page_size = min(max(page_size, 1), 100)
    offset = (safe_page - 1) * safe_page_size

    base_where = (
        User.gitlab_user_id == user_id,
        CommitStat.committed_at >= start,
        CommitStat.committed_at < end,
    )
    if not _is_global_repo(repo_id):
        base_where = base_where + (CommitStat.repo_id == repo_id,)

    total_stmt = (
        select(func.count(CommitStat.id))
        .join(User, User.id == CommitStat.user_id)
        .where(*base_where)
    )
    total = int(session.execute(total_stmt).scalar_one() or 0)

    stmt = (
        select(
            CommitStat.id,
            CommitStat.commit_sha,
            CommitStat.committed_at,
            CommitStat.additions,
            CommitStat.files_changed,
            CommitStat.message,
            CommitStat.ai_generated_lines,
            Repo.id.label("repo_id"),
            Repo.name.label("repo_name"),
            Repo.web_url.label("repo_web_url"),
        )
        .join(User, User.id == CommitStat.user_id)
        .join(Repo, Repo.id == CommitStat.repo_id)
        .where(*base_where)
        .order_by(CommitStat.committed_at.desc(), CommitStat.id.desc())
        .offset(offset)
        .limit(safe_page_size)
    )
    rows = session.execute(stmt).all()
    items: list[dict[str, Any]] = []
    for row in rows:
        additions = int(row.additions or 0)
        ai_generated_lines = int(row.ai_generated_lines or 0)
        items.append(
            {
                "id": int(row.id),
                "commit_sha": row.commit_sha,
                "committed_at": row.committed_at.isoformat() if row.committed_at else None,
                "additions": additions,
                "files_changed": int(row.files_changed or 0),
                "message": row.message,
                "repo_id": int(row.repo_id),
                "repo_name": row.repo_name,
                "repo_web_url": row.repo_web_url,
                "ai_generated_lines": ai_generated_lines,
                "human_generated_lines": additions - ai_generated_lines,
                "ai_ratio": round(ai_generated_lines / additions, 2) if additions > 0 else 0.0,
            }
        )

    total_pages = (total + safe_page_size - 1) // safe_page_size if total else 0
    return {
        "repo_id": repo_id,
        "user_id": user_id,
        "year": year,
        "month": month,
        "page": safe_page,
        "page_size": safe_page_size,
        "total": total,
        "total_pages": total_pages,
        "items": items,
    }
