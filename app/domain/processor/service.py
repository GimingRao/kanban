from __future__ import annotations

import logging
from datetime import date
from typing import Any

from sqlalchemy import desc, func, literal, select
from sqlalchemy.orm import Session

from app.core.models import (
    CommitStat,
    DailyStat,
    Department,
    Repo,
    User,
)
from app.domain.ai_code_matching import batch_match_and_mark_ai_lines
from app.domain.departments.service import get_subdepartment_ids
from app.utils.workdays import count_workdays, is_workday

logger = logging.getLogger(__name__)


def _is_global_repo(repo_id: int) -> bool:
    return repo_id == -1


def process_commit_stats(session: Session, stats: list[dict[str, Any]]) -> None:
    """处理 commit 统计数据并更新 AI 匹配结果。

    该函数执行以下操作：
    1. 创建新的 CommitStat 记录（跳过已存在的）
    2. 更新 DailyStat 聚合数据
    3. 对新创建的 commits 执行 AI 代码行匹配
    4. 更新 CommitStat.ai_generated_lines 字段
    """
    # Cache daily aggregates to avoid re-querying the same (repo, user, day).
    daily_cache: dict[tuple[int, int, date], DailyStat] = {}
    seen_shas: set[str] = set()

    # 收集新创建的 commit 和它们的 diff，用于 AI 匹配
    new_commits_with_diffs: list[tuple[CommitStat, str]] = []

    for item in stats:
        commit_sha = item["commit_sha"]
        if commit_sha in seen_shas:
            continue
        seen_shas.add(commit_sha)
        exists_stmt = select(CommitStat.id).where(CommitStat.commit_sha == commit_sha)
        if session.execute(exists_stmt).first():
            continue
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
        session.flush()  # 确保 commit.id 已生成

        # 收集 diff 内容用于 AI 匹配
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
                    deleted=0,
                    commits_count=0,
                )
                session.add(daily)
            daily_cache[cache_key] = daily

        daily.added += item["additions"]
        daily.deleted += item["deletions"]
        daily.commits_count += 1

    # 对新创建的 commits 执行 AI 代码行匹配
    if new_commits_with_diffs:
        try:
            match_results = batch_match_and_mark_ai_lines(
                session, new_commits_with_diffs, days_window=30
            )

            # 更新每个 commit 的 ai_generated_lines 字段
            # match_results 返回 dict[commit_id, matched_count]
            for commit, _ in new_commits_with_diffs:
                if commit.id in match_results:
                    commit.ai_generated_lines = match_results[commit.id]

            total_matched = sum(match_results.values())
            total_commits = len(new_commits_with_diffs)
            logger.info(
                f"AI 匹配完成: {total_commits} 个新 commits 中 "
                f"匹配到 {total_matched} 行 AI 生成代码"
            )
        except Exception as e:
            logger.error(f"AI 代码行匹配失败: {e}", exc_info=True)
            # 匹配失败不影响 commit 记录的创建
            # ai_generated_lines 保持默认值 0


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


def get_repo_daily_metrics(
    session: Session,
    repo_id: int,
    months: int = 1,
    year: int | None = None,
    month: int | None = None,
) -> dict[str, Any]:
    """获取仓库日聚合指标，包含AI统计信息。

    Args:
        session: 数据库会话
        repo_id: 仓库ID，-1 表示全局
        months: 统计月数
        year: 指定年份（与month一起使用）
        month: 指定月份（与year一起使用）

    Returns:
        包含日聚合数据的字典，每条记录包含:
            - day: 日期字符串
            - added: 当日新增代码行数
            - deleted: 当日删除代码行数
            - net_lines: 当日净增行数
            - commits_count: 当日提交次数
            - ai_generated_lines: 当日AI生成的代码行数
            - ai_generated_ratio: 当日AI生成行数占比
            - human_generated_lines: 当日人工生成的代码行数
    """
    start, end = _month_window(months, anchor_year=year, anchor_month=month)

    # 按日期聚合查询 DailyStat
    day_expr = DailyStat.day.label("day")
    added_sum = func.coalesce(func.sum(DailyStat.added), 0)
    deleted_sum = func.coalesce(func.sum(DailyStat.deleted), 0)
    commits_sum = func.coalesce(func.sum(DailyStat.commits_count), 0)

    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

    stmt = (
        select(
            day_expr,
            added_sum.label("total_added"),
            deleted_sum.label("total_deleted"),
            commits_sum.label("commits"),
        )
        .where(*where_clauses)
        .group_by(DailyStat.day)
        .order_by(DailyStat.day.asc())
    )

    rows = session.execute(stmt).all()

    # 获取所有日期的AI生成行数
    # 需要从 CommitStat 表聚合计算
    ai_lines_map: dict[date, int] = {}
    if rows:
        ai_where_clauses = [
            CommitStat.committed_at >= start,
            CommitStat.committed_at < end,
        ]
        if not _is_global_repo(repo_id):
            ai_where_clauses.append(CommitStat.repo_id == repo_id)

        # 按日期分组聚合AI生成行数
        ai_stmt = (
            select(
                func.date(CommitStat.committed_at).label("commit_date"),
                func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label("ai_lines"),
            )
            .where(*ai_where_clauses)
            .group_by(func.date(CommitStat.committed_at))
        )
        ai_rows = session.execute(ai_stmt).all()
        ai_lines_map = {row.commit_date: int(row.ai_lines) for row in ai_rows}

    # 构建响应数据
    series: list[dict[str, Any]] = []
    for row in rows:
        day = row.day
        total_added = int(row.total_added or 0)
        total_deleted = int(row.total_deleted or 0)
        net_lines = total_added - total_deleted
        commits = int(row.commits or 0)

        # AI统计字段
        ai_generated_lines = ai_lines_map.get(day, 0)
        ai_generated_ratio = (
            round(ai_generated_lines / total_added, 2) if total_added > 0 else 0.0
        )
        human_generated_lines = total_added - ai_generated_lines

        series.append(
            {
                "day": day.isoformat(),
                "added": total_added,
                "deleted": total_deleted,
                "net_lines": net_lines,
                "commits_count": commits,
                "ai_generated_lines": ai_generated_lines,
                "ai_generated_ratio": ai_generated_ratio,
                "human_generated_lines": human_generated_lines,
            }
        )

    return {
        "repo_id": repo_id,
        "period": "daily",
        "months": months,
        "series": series,
    }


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

    active_users_expr = func.count(func.distinct(User.gitlab_user_id)).label(
        "active_users"
    )
    stmt = (
        select(*base_metrics, active_users_expr)
        .join(User, User.id == DailyStat.user_id)
        .where(*where_clauses)
    )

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
    department_id: int | None = None,
) -> dict[str, Any]:
    """获取仓库排行榜数据，支持多种排序方式。

    Args:
        session: 数据库会话
        repo_id: 仓库ID，-1 表示全局
        months: 统计月数
        limit: 返回条数限制
        sort: 排序字段，可选值:
            - additions: 按新增代码行数排序
            - commits_count: 按提交次数排序
            - ai_generated_lines: 按AI生成代码行数排序
            - ai_generated_ratio: 按AI生成代码占比排序
        year: 指定年份（与month一起使用）
        month: 指定月份（与year一起使用）
        department_id: 部门ID，用于过滤部门及其子部门用户

    Returns:
        包含排行榜数据的字典
    """
    start, end = _month_window(months, anchor_year=year, anchor_month=month)
    total_workdays = _sum_workdays_in_window(start, end)

    added_sum = func.coalesce(func.sum(DailyStat.added), 0)
    deleted_sum = func.coalesce(func.sum(DailyStat.deleted), 0)
    commits_sum = func.coalesce(func.sum(DailyStat.commits_count), 0)
    net_expr = added_sum - deleted_sum
    per_workday_expr = (
        added_sum / literal(float(total_workdays)) if total_workdays else added_sum
    )

    # 支持新的排序字段
    # ai_generated_lines 和 ai_generated_ratio 需要在主查询后计算
    # 对于这些字段，我们先获取数据再进行内存排序
    sort_by = sort
    requires_post_sort = sort_by in ("ai_generated_lines", "ai_generated_ratio")

    order_expr = {
        "additions": added_sum,
        "commits_count": commits_sum,
        "net": net_expr,
        "per_workday": per_workday_expr,
    }.get(sort_by, net_expr)

    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

    # 部门过滤逻辑：包含指定部门及其所有子部门
    if department_id is not None:
        if department_id == -1:
            where_clauses.append(User.department_id.is_(None))
        else:
            subdept_ids = get_subdepartment_ids(session, department_id)
            if subdept_ids:
                where_clauses.append(User.department_id.in_(subdept_ids))
            else:
                # 部门不存在，返回空结果
                where_clauses.append(User.id == -1)

    user_key = User.gitlab_user_id.label("user_key")
    name_expr = func.max(User.name).label("name")
    username_expr = func.max(User.username).label("username")
    department_id_expr = func.max(User.department_id).label("department_id")
    department_name_expr = func.max(Department.name).label("department_name")

    # 当需要按 AI 字段排序时，不在此处 limit，避免遗漏真正 AI 最高的用户
    # 改为在获取完整数据并计算 AI 字段后，在内存中排序并截断
    query_limit = None if requires_post_sort else limit

    stmt = (
        select(
            user_key,
            name_expr,
            username_expr,
            added_sum.label("lines_added"),
            deleted_sum.label("lines_removed"),
            commits_sum.label("commits"),
            net_expr.label("net_lines"),
            department_id_expr,
            department_name_expr,
        )
        .join(DailyStat, DailyStat.user_id == User.id)
        .outerjoin(Department, Department.id == User.department_id)
        .where(*where_clauses)
        .group_by(User.gitlab_user_id)
        .order_by(desc(order_expr), desc(added_sum))
        .limit(query_limit)
    )

    rows = session.execute(stmt).all()

    # 获取用户ID列表，用于查询AI生成行数
    user_ids = [int(row.user_key) for row in rows]

    # 查询每个用户的AI生成行数
    ai_lines_map: dict[int, int] = {}
    if user_ids:
        ai_where_clauses = [
            CommitStat.committed_at >= start,
            CommitStat.committed_at < end,
            User.gitlab_user_id.in_(user_ids),
        ]
        if not _is_global_repo(repo_id):
            ai_where_clauses.append(CommitStat.repo_id == repo_id)

        ai_stmt = (
            select(
                User.gitlab_user_id,
                func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label(
                    "ai_lines"
                ),
            )
            .join(User, User.id == CommitStat.user_id)
            .where(*ai_where_clauses)
            .group_by(User.gitlab_user_id)
        )
        ai_rows = session.execute(ai_stmt).all()
        ai_lines_map = {int(row.gitlab_user_id): int(row.ai_lines) for row in ai_rows}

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

        # AI 统计字段
        ai_generated_lines = ai_lines_map.get(int(row.user_key), 0)
        ai_generated_ratio = (
            round(ai_generated_lines / lines_added, 2) if lines_added > 0 else 0.0
        )
        human_generated_lines = lines_added - ai_generated_lines

        items.append(
            {
                "rank": idx,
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
                "department_id": int(row.department_id) if row.department_id else None,
                "department_name": row.department_name,
                # AI 统计字段
                "ai_generated_lines": ai_generated_lines,
                "ai_generated_ratio": ai_generated_ratio,
                "human_generated_lines": human_generated_lines,
            }
        )

    # 如果需要按 AI 字段排序，在内存中进行排序
    if requires_post_sort:
        if sort_by == "ai_generated_lines":
            items.sort(key=lambda x: x["ai_generated_lines"], reverse=True)
        elif sort_by == "ai_generated_ratio":
            items.sort(key=lambda x: x["ai_generated_ratio"], reverse=True)

        # 重新分配排名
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
    """获取仓库月聚合指标，包含AI统计信息。

    Args:
        session: 数据库会话
        repo_id: 仓库ID，-1 表示全局
        months: 统计月数
        year: 指定年份（与month一起使用）
        month: 指定月份（与year一起使用）

    Returns:
        包含月聚合数据的字典，每条记录包含:
            - month: 月份字符串
            - total_added: 当月新增代码行数
            - total_deleted: 当月删除代码行数
            - net_lines: 当月净增行数
            - commits: 当月提交次数
            - active_users: 当月活跃用户数
            - workdays: 当月工作日数
            - avg_per_person: 人均新增行数
            - avg_per_day: 日均新增行数
            - ai_generated_lines: 当月AI生成的代码行数
            - ai_generated_ratio: 当月AI生成行数占比
            - human_generated_lines: 当月人工生成的代码行数
    """
    start, end = _month_window(months, anchor_year=year, anchor_month=month)

    year_expr = func.extract("year", DailyStat.day)
    month_expr = func.extract("month", DailyStat.day)

    added_sum = func.coalesce(func.sum(DailyStat.added), 0)
    deleted_sum = func.coalesce(func.sum(DailyStat.deleted), 0)
    commits_sum = func.coalesce(func.sum(DailyStat.commits_count), 0)
    where_clauses = [DailyStat.day >= start, DailyStat.day < end]
    if not _is_global_repo(repo_id):
        where_clauses.append(DailyStat.repo_id == repo_id)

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

    rows = session.execute(stmt).all()

    # 获取每个月的AI生成行数
    # 需要从 CommitStat 表按月聚合计算
    ai_lines_map: dict[tuple[int, int], int] = {}
    if rows:
        ai_where_clauses = [
            CommitStat.committed_at >= start,
            CommitStat.committed_at < end,
        ]
        if not _is_global_repo(repo_id):
            ai_where_clauses.append(CommitStat.repo_id == repo_id)

        # 按月分组聚合AI生成行数
        ai_year_expr = func.extract("year", CommitStat.committed_at)
        ai_month_expr = func.extract("month", CommitStat.committed_at)
        ai_stmt = (
            select(
                ai_year_expr.label("year"),
                ai_month_expr.label("month"),
                func.coalesce(func.sum(CommitStat.ai_generated_lines), 0).label(
                    "ai_lines"
                ),
            )
            .where(*ai_where_clauses)
            .group_by(ai_year_expr, ai_month_expr)
        )
        ai_rows = session.execute(ai_stmt).all()
        ai_lines_map = {
            (int(row.year), int(row.month)): int(row.ai_lines) for row in ai_rows
        }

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

        # AI统计字段
        ai_generated_lines = ai_lines_map.get((year, month), 0)
        ai_generated_ratio = (
            round(ai_generated_lines / total_added, 2) if total_added > 0 else 0.0
        )
        human_generated_lines = total_added - ai_generated_lines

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
                "ai_generated_lines": ai_generated_lines,
                "ai_generated_ratio": ai_generated_ratio,
                "human_generated_lines": human_generated_lines,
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
            CommitStat.deletions,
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
        committed_at = row.committed_at.isoformat() if row.committed_at else None
        additions = int(row.additions or 0)
        ai_generated_lines = int(row.ai_generated_lines or 0)
        human_generated_lines = additions - ai_generated_lines
        ai_ratio = round(ai_generated_lines / additions, 2) if additions > 0 else 0.0

        item = {
            "id": int(row.id),
            "commit_sha": row.commit_sha,
            "committed_at": committed_at,
            "additions": additions,
            "deletions": int(row.deletions or 0),
            "files_changed": int(row.files_changed or 0),
            "message": row.message,
        }
        item.update(
            {
                "repo_id": int(row.repo_id),
                "repo_name": row.repo_name,
                "repo_web_url": row.repo_web_url,
                "ai_generated_lines": ai_generated_lines,
                "human_generated_lines": human_generated_lines,
                "ai_ratio": ai_ratio,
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
