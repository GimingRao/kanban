from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import and_, delete, desc, func, literal, select
from sqlalchemy.orm import Session

from app.core.models import CommitStat, DailyStat, Department, Repo, User
from app.domain.ai_code_matching import batch_match_and_mark_ai_lines
from app.domain.departments.service import get_subdepartment_ids
from app.utils.workdays import count_workdays

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DailyStatsRebuildSummary:
    """记录 DailyStat 重建结果。"""

    scanned_commits: int
    rebuilt_rows: int
    deleted_rows: int


def _is_global_repo(repo_id: int) -> bool:
    """判断是否为全仓库视图。"""
    return repo_id == -1


def _apply_ai_match_results(
    commits_with_diffs: list[tuple[CommitStat, str]],
    match_results: dict[int, int],
) -> None:
    """将匹配结果统一回写到提交对象。"""
    for commit, _diff_content in commits_with_diffs:
        commit.ai_generated_lines = int(match_results.get(commit.id, 0))


def process_commit_stats(session: Session, stats: list[dict[str, Any]]) -> None:
    """写入提交统计并同步更新 DailyStat 聚合。"""
    daily_cache: dict[tuple[int, int, date], DailyStat] = {}
    seen_commit_urls: set[str] = set()
    seen_repo_fingerprints: set[tuple[int, str]] = set()
    new_commits_with_diffs: list[tuple[CommitStat, str]] = []
    skipped_duplicate_in_batch = 0
    skipped_existing_in_db = 0
    skipped_fingerprint_in_batch = 0
    skipped_fingerprint_in_db = 0
    inserted_commits = 0

    # 预查 Agent 用户 ID 集合：Agent 账号的 commit 全部计入 AI 代码，跳过行级匹配。
    all_user_ids = {int(item["user_id"]) for item in stats if item.get("user_id") is not None}
    agent_user_ids: set[int] = set()
    if all_user_ids:
        agent_rows = session.execute(
            select(User.id).where(User.id.in_(all_user_ids), User.is_agent == True)  # noqa: E712
        ).all()
        agent_user_ids = {int(r[0]) for r in agent_rows}

    for item in stats:
        commit_url = str(item["commit_url"]).strip()
        patch_fingerprint = str(item["patch_fingerprint"]).strip()
        if not commit_url:
            raise ValueError("commit_url is required")
        if not patch_fingerprint:
            raise ValueError("patch_fingerprint is required")

        repo_id = int(item["repo_id"])
        if commit_url in seen_commit_urls:
            skipped_duplicate_in_batch += 1
            continue

        batch_fingerprint_key = (repo_id, patch_fingerprint)
        if batch_fingerprint_key in seen_repo_fingerprints:
            skipped_fingerprint_in_batch += 1
            continue

        seen_commit_urls.add(commit_url)
        seen_repo_fingerprints.add(batch_fingerprint_key)

        commit_exists_stmt = select(CommitStat.id).where(
            CommitStat.commit_url == commit_url,
            CommitStat.is_deleted == False,
        )
        if session.execute(commit_exists_stmt).first():
            skipped_existing_in_db += 1
            continue

        fingerprint_exists_stmt = select(CommitStat.id).where(
            and_(
                CommitStat.repo_id == repo_id,
                CommitStat.patch_fingerprint == patch_fingerprint,
                CommitStat.is_deleted == False,
            )
        )
        if session.execute(fingerprint_exists_stmt).first():
            skipped_fingerprint_in_db += 1
            continue

        commit = CommitStat(
            repo_id=repo_id,
            user_id=item["user_id"],
            commit_url=commit_url,
            patch_fingerprint=patch_fingerprint,
            committed_at=item["committed_at"],
            additions=item["additions"],
            files_changed=item["files_changed"],
            message=item.get("message"),
            diff_content=item.get("diff", ""),
        )
        session.add(commit)
        session.flush()
        inserted_commits += 1

        diff_content = item.get("diff", "")
        if diff_content and item["user_id"] in agent_user_ids:
            # Agent 账号：全部新增行直接计为 AI 代码，且不进入行级匹配（避免被覆盖回 0）。
            commit.ai_generated_lines = commit.additions
        elif diff_content:
            new_commits_with_diffs.append((commit, diff_content))

        day_value = item["committed_at"].date()
        cache_key = (repo_id, item["user_id"], day_value)
        daily = daily_cache.get(cache_key)
        if daily is None:
            stmt = select(DailyStat).where(
                DailyStat.repo_id == repo_id,
                DailyStat.user_id == item["user_id"],
                DailyStat.day == day_value,
            )
            daily = session.execute(stmt).scalars().first()
            if daily is None:
                daily = DailyStat(
                    repo_id=repo_id,
                    user_id=item["user_id"],
                    day=day_value,
                    added=0,
                    commits_count=0,
                )
                session.add(daily)
            daily_cache[cache_key] = daily

        daily.added += int(item["additions"])
        daily.commits_count += 1

    logger.info(
        "process_commit_stats finished input=%s inserted=%s skipped_existing_commit=%s skipped_batch_commit=%s skipped_existing_patch=%s skipped_batch_patch=%s",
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
        days_window = 30
        match_results = batch_match_and_mark_ai_lines(session, new_commits_with_diffs, days_window=days_window)
        _apply_ai_match_results(new_commits_with_diffs, match_results)
    except Exception as exc:
        logger.error("AI code matching failed: %s", exc, exc_info=True)


def rebuild_daily_stats_from_commit_stats(
    session: Session,
    *,
    repo_id: int | None = None,
    user_id: int | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> DailyStatsRebuildSummary:
    """按 commit_stats 全量重建指定范围内的 DailyStat 聚合。"""
    commit_filters = _build_commit_stat_filters(
        repo_id=repo_id,
        user_id=user_id,
        start=start,
        end=end,
    )
    day_filters = _build_daily_stat_filters(
        repo_id=repo_id,
        user_id=user_id,
        start=start,
        end=end,
    )

    scanned_commits = int(
        session.execute(select(func.count(CommitStat.id)).where(*commit_filters)).scalar() or 0
    )
    deleted_rows = int(session.execute(delete(DailyStat).where(*day_filters)).rowcount or 0)

    aggregated_rows = session.execute(
        select(
            CommitStat.repo_id,
            CommitStat.user_id,
            func.date(CommitStat.committed_at).label("day"),
            func.coalesce(func.sum(CommitStat.additions), 0).label("added"),
            func.count(CommitStat.id).label("commits_count"),
        )
        .where(*commit_filters)
        .group_by(
            CommitStat.repo_id,
            CommitStat.user_id,
            func.date(CommitStat.committed_at),
        )
        .order_by(
            CommitStat.repo_id.asc(),
            CommitStat.user_id.asc(),
            func.date(CommitStat.committed_at).asc(),
        )
    ).all()

    rebuilt_rows = 0
    for row in aggregated_rows:
        day_value = row.day
        if isinstance(day_value, str):
            day_value = date.fromisoformat(day_value)
        session.add(
            DailyStat(
                repo_id=int(row.repo_id),
                user_id=int(row.user_id),
                day=day_value,
                added=int(row.added or 0),
                commits_count=int(row.commits_count or 0),
            )
        )
        rebuilt_rows += 1

    logger.info(
        "rebuild_daily_stats_from_commit_stats finished repo_id=%s user_id=%s start=%s end=%s scanned_commits=%s deleted_rows=%s rebuilt_rows=%s",
        repo_id,
        user_id,
        start,
        end,
        scanned_commits,
        deleted_rows,
        rebuilt_rows,
    )
    return DailyStatsRebuildSummary(
        scanned_commits=scanned_commits,
        rebuilt_rows=rebuilt_rows,
        deleted_rows=deleted_rows,
    )


def _build_commit_stat_filters(
    *,
    repo_id: int | None,
    user_id: int | None,
    start: datetime | None,
    end: datetime | None,
) -> list[Any]:
    """构建 commit_stats 查询过滤条件。"""
    filters: list[Any] = [CommitStat.is_deleted == False]
    if repo_id is not None:
        filters.append(CommitStat.repo_id == repo_id)
    if user_id is not None:
        filters.append(CommitStat.user_id == user_id)
    if start is not None:
        filters.append(CommitStat.committed_at >= start)
    if end is not None:
        filters.append(CommitStat.committed_at < end)
    return filters


def _build_daily_stat_filters(
    *,
    repo_id: int | None,
    user_id: int | None,
    start: datetime | None,
    end: datetime | None,
) -> list[Any]:
    """构建 daily_stats 删除过滤条件。"""
    filters: list[Any] = []
    if repo_id is not None:
        filters.append(DailyStat.repo_id == repo_id)
    if user_id is not None:
        filters.append(DailyStat.user_id == user_id)
    if start is not None:
        filters.append(DailyStat.day >= start.date())
    if end is not None:
        filters.append(DailyStat.day < end.date())
    return filters


def _start_of_month(day: date) -> date:
    """返回月份第一天。"""
    return date(day.year, day.month, 1)


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    """对年月执行按月偏移。"""
    total = (year * 12 + (month - 1)) + delta
    new_year = total // 12
    new_month = total % 12 + 1
    return new_year, new_month


def _month_window(
    months: int,
    anchor_year: int | None = None,
    anchor_month: int | None = None,
) -> tuple[date, date]:
    """计算统计窗口，结束时间保持右开区间。"""
    if anchor_year and anchor_month:
        end_year, end_month = _shift_month(anchor_year, anchor_month, 1)
        end = date(end_year, end_month, 1)
    else:
        today = date.today()
        current = _start_of_month(today)
        end_year, end_month = _shift_month(current.year, current.month, 1)
        end = date(end_year, end_month, 1)
    start_year, start_month = _shift_month(end.year, end.month, -months)
    start = date(start_year, start_month, 1)
    return start, end


def _sum_workdays_in_window(start: date, end: date) -> int:
    """统计窗口内的工作日总数。"""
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
    """按天聚合 AI 行数，用于日趋势接口。"""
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
    """按月聚合 AI 行数，用于总览接口。"""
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
    """查询仓库按天聚合的代码统计。"""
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
    """返回仓库列表。"""
    rows = session.execute(select(Repo).order_by(Repo.name.asc())).scalars().all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "repo_key": row.repo_key,
            "project_name": row.project_name,
            "web_url": row.web_url,
            "aliases": list(row.aliases),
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
    """查询仓库在统计窗口内的总量指标。"""
    start, end = _month_window(months, anchor_year=year, anchor_month=month)
    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

    stmt = (
        select(
            func.coalesce(func.sum(DailyStat.added), 0).label("total_added"),
            func.coalesce(func.sum(DailyStat.commits_count), 0).label("commits"),
            func.count(func.distinct(User.id)).label("active_users"),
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

