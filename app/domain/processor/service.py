from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import desc, func, literal, select
from sqlalchemy.orm import Session

from app.core.models import CommitStat, DailyStat, Repo, User
from app.utils.workdays import count_workdays


def _is_global_repo(repo_id: int) -> bool:
    return repo_id == -1


def process_commit_stats(session: Session, stats: list[dict[str, Any]]) -> None:
    # Cache daily aggregates to avoid re-querying the same (repo, user, day).
    daily_cache: dict[tuple[int, int, date], DailyStat] = {}

    for item in stats:
        commit = CommitStat(
            repo_id=item["repo_id"],
            user_id=item["user_id"],
            commit_sha=item["commit_sha"],
            committed_at=item["committed_at"],
            additions=item["additions"],
            deletions=item["deletions"],
            files_changed=item["files_changed"],
            message=item.get("message"),
        )
        session.add(commit)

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
                    deleted=0,
                    commits_count=0,
                )
                session.add(daily)
            daily_cache[cache_key] = daily

        daily.added += item["additions"]
        daily.deleted += item["deletions"]
        daily.commits_count += 1


def get_monthly_avg(
    session: Session,
    repo_id: int,
    user_id: int,
    year: int,
    month: int,
) -> dict[str, float]:
    start_day = date(year, month, 1)
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)

    stmt = select(
        func.coalesce(func.sum(DailyStat.added), 0),
        func.coalesce(func.sum(DailyStat.deleted), 0),
    ).where(
        DailyStat.repo_id == repo_id,
        DailyStat.user_id == user_id,
        DailyStat.day >= start_day,
        DailyStat.day < next_month,
    )
    total_added, total_deleted = session.execute(stmt).one()

    workdays = count_workdays(year, month)
    if workdays == 0:
        return {"avg_added": 0.0, "avg_deleted": 0.0}

    return {
        "avg_added": float(total_added) / workdays,
        "avg_deleted": float(total_deleted) / workdays,
    }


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
    # start/end are month boundaries; accumulate per-month workdays.
    total = 0
    cursor = start
    while cursor < end:
        total += count_workdays(cursor.year, cursor.month)
        next_year, next_month = _shift_month(cursor.year, cursor.month, 1)
        cursor = date(next_year, next_month, 1)
    return total


def list_repos(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(
        select(Repo.id, Repo.name, Repo.repo_key, Repo.web_url).order_by(Repo.name.asc())
    ).all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "repo_key": row.repo_key,
            "web_url": row.web_url,
        }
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

    base_metrics = [
        func.coalesce(func.sum(DailyStat.added), 0).label("total_added"),
        func.coalesce(func.sum(DailyStat.deleted), 0).label("total_deleted"),
        func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits"),
    ]

    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

    if _is_global_repo(repo_id):
        # In global mode, deduplicate users across repos by gitlab_user_id.
        active_users_expr = func.count(func.distinct(User.gitlab_user_id)).label(
            "active_users"
        )
        stmt = (
            select(*base_metrics, active_users_expr)
            .join(User, User.id == DailyStat.user_id)
            .where(*where_clauses)
        )
    else:
        active_users_expr = func.count(func.distinct(DailyStat.user_id)).label(
            "active_users"
        )
        stmt = select(*base_metrics, active_users_expr).where(*where_clauses)

    row = session.execute(stmt).one()
    total_added = int(row.total_added or 0)
    total_deleted = int(row.total_deleted or 0)

    return {
        "repo_id": repo_id,
        "period": "month",
        "months": months,
        "total_added": total_added,
        "total_deleted": total_deleted,
        "net_lines": total_added - total_deleted,
        "commits": int(row.commits or 0),
        "active_users": int(row.active_users or 0),
    }


def get_repo_leaderboard(
    session: Session,
    repo_id: int,
    months: int = 1,
    limit: int = 20,
    sort: str = "net",
    year: int | None = None,
    month: int | None = None,
) -> dict[str, Any]:
    start, end = _month_window(months, anchor_year=year, anchor_month=month)
    total_workdays = _sum_workdays_in_window(start, end)

    added_sum = func.coalesce(func.sum(DailyStat.added), 0)
    deleted_sum = func.coalesce(func.sum(DailyStat.deleted), 0)
    commits_sum = func.coalesce(func.sum(DailyStat.commits_count), 0)
    net_expr = added_sum - deleted_sum
    per_workday_expr = (
        added_sum / literal(float(total_workdays)) if total_workdays else added_sum
    )

    order_expr = {
        "added": added_sum,
        "commits": commits_sum,
        "net": net_expr,
        "per_workday": per_workday_expr,
    }.get(sort, net_expr)

    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

    if _is_global_repo(repo_id):
        # Global mode groups by gitlab_user_id to merge identities across repos.
        user_key = User.gitlab_user_id.label("user_key")
        name_expr = func.max(User.name).label("name")
        username_expr = func.max(User.username).label("username")
        stmt = (
            select(
                user_key,
                name_expr,
                username_expr,
                added_sum.label("lines_added"),
                deleted_sum.label("lines_removed"),
                commits_sum.label("commits"),
                net_expr.label("net_lines"),
            )
            .join(DailyStat, DailyStat.user_id == User.id)
            .where(*where_clauses)
            .group_by(User.gitlab_user_id)
            .order_by(desc(order_expr), desc(added_sum))
            .limit(limit)
        )
    else:
        stmt = (
            select(
                User.id.label("user_key"),
                User.name.label("name"),
                User.username.label("username"),
                added_sum.label("lines_added"),
                deleted_sum.label("lines_removed"),
                commits_sum.label("commits"),
                net_expr.label("net_lines"),
            )
            .join(DailyStat, DailyStat.user_id == User.id)
            .where(*where_clauses)
            .group_by(User.id, User.name, User.username)
            .order_by(desc(order_expr), desc(added_sum))
            .limit(limit)
        )

    rows = session.execute(stmt).all()
    items: list[dict[str, Any]] = []

    for idx, row in enumerate(rows, start=1):
        name = row.name or row.username or f"user-{row.user_key}"
        net_lines = int(row.net_lines or 0)
        lines_added = int(row.lines_added or 0)
        lines_removed = int(row.lines_removed or 0)
        added_per_workday = (lines_added / total_workdays) if total_workdays else 0.0
        removed_per_workday = (
            lines_removed / total_workdays if total_workdays else 0.0
        )
        items.append(
            {
                "rank": idx,
                # In global mode this is gitlab_user_id; otherwise it is repo-scoped user.id.
                "user_id": int(row.user_key),
                "name": name,
                "username": row.username,
                "commits": int(row.commits or 0),
                "lines_added": lines_added,
                "lines_removed": lines_removed,
                "net_lines": net_lines,
                "workdays": total_workdays,
                "added_per_workday": round(added_per_workday, 2),
                "removed_per_workday": round(removed_per_workday, 2),
            }
        )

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

    added_sum = func.coalesce(func.sum(DailyStat.added), 0)
    deleted_sum = func.coalesce(func.sum(DailyStat.deleted), 0)
    commits_sum = func.coalesce(func.sum(DailyStat.commits_count), 0)
    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

    if _is_global_repo(repo_id):
        active_users = func.count(func.distinct(User.gitlab_user_id))
        stmt = (
            select(
                year_expr.label("year"),
                month_expr.label("month"),
                added_sum.label("total_added"),
                deleted_sum.label("total_deleted"),
                commits_sum.label("commits"),
                active_users.label("active_users"),
            )
            .join(User, User.id == DailyStat.user_id)
            .where(*where_clauses)
            .group_by(year_expr, month_expr)
            .order_by(year_expr.asc(), month_expr.asc())
        )
    else:
        active_users = func.count(func.distinct(DailyStat.user_id))
        stmt = (
            select(
                year_expr.label("year"),
                month_expr.label("month"),
                added_sum.label("total_added"),
                deleted_sum.label("total_deleted"),
                commits_sum.label("commits"),
                active_users.label("active_users"),
            )
            .where(*where_clauses)
            .group_by(year_expr, month_expr)
            .order_by(year_expr.asc(), month_expr.asc())
        )

    rows = session.execute(stmt).all()

    series: list[dict[str, Any]] = []
    avg_per_person_values: list[float] = []
    avg_per_day_values: list[float] = []

    for row in rows:
        year = int(row.year)
        month = int(row.month)
        month_str = f"{year:04d}-{month:02d}"

        total_added = int(row.total_added or 0)
        total_deleted = int(row.total_deleted or 0)
        net_lines = total_added - total_deleted
        commits = int(row.commits or 0)
        actives = int(row.active_users or 0)

        workdays = count_workdays(year, month)
        avg_per_person = (total_added / actives) if actives else 0.0
        avg_per_day = (total_added / workdays) if workdays else 0.0

        avg_per_person_values.append(avg_per_person)
        avg_per_day_values.append(avg_per_day)

        series.append(
            {
                "month": month_str,
                "total_added": total_added,
                "total_deleted": total_deleted,
                "net_lines": net_lines,
                "commits": commits,
                "active_users": actives,
                "workdays": workdays,
                "avg_per_person": round(avg_per_person, 2),
                "avg_per_day": round(avg_per_day, 2),
            }
        )

    summary = {
        "avg_per_person": round(
            sum(avg_per_person_values) / len(avg_per_person_values), 2
        )
        if avg_per_person_values
        else 0.0,
        "avg_per_day": round(sum(avg_per_day_values) / len(avg_per_day_values), 2)
        if avg_per_day_values
        else 0.0,
    }

    return {
        "repo_id": repo_id,
        "months": months,
        "series": series,
        "summary": summary,
    }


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

    if _is_global_repo(repo_id):
        # Global mode: user_id is gitlab_user_id; merge across repos.
        base_where = (
            User.gitlab_user_id == user_id,
            CommitStat.committed_at >= start,
            CommitStat.committed_at < end,
        )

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
                CommitStat.deletions,
                CommitStat.files_changed,
                CommitStat.message,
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
    else:
        base_where = (
            CommitStat.repo_id == repo_id,
            CommitStat.user_id == user_id,
            CommitStat.committed_at >= start,
            CommitStat.committed_at < end,
        )

        total_stmt = select(func.count(CommitStat.id)).where(*base_where)
        total = int(session.execute(total_stmt).scalar_one() or 0)

        stmt = (
            select(
                CommitStat.id,
                CommitStat.commit_sha,
                CommitStat.committed_at,
                CommitStat.additions,
                CommitStat.deletions,
                CommitStat.files_changed,
                CommitStat.message,
            )
            .where(*base_where)
            .order_by(CommitStat.committed_at.desc(), CommitStat.id.desc())
            .offset(offset)
            .limit(safe_page_size)
        )

    rows = session.execute(stmt).all()
    items: list[dict[str, Any]] = []
    for row in rows:
        committed_at = row.committed_at.isoformat() if row.committed_at else None
        item = {
            "id": int(row.id),
            "commit_sha": row.commit_sha,
            "committed_at": committed_at,
            "additions": int(row.additions or 0),
            "deletions": int(row.deletions or 0),
            "files_changed": int(row.files_changed or 0),
            "message": row.message,
        }
        if _is_global_repo(repo_id):
            item.update(
                {
                    "repo_id": int(row.repo_id),
                    "repo_name": row.repo_name,
                    "repo_web_url": row.repo_web_url,
                }
            )
        items.append(item)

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
