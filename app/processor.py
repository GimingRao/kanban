from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from .models import CommitStat, DailyStat
from .workdays import count_workdays


def process_commit_stats(session: Session, stats: list[dict[str, Any]]) -> None:
    # 内存缓存，避免同一个 (repo_id, user_id, day) 重复创建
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

        # 先从缓存查找
        daily = daily_cache.get(cache_key)
        if not daily:
            # 缓存没有，从数据库查找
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
            # 加入缓存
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
