from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.models import AICodeLine, AICodeRecord, CommitStat, Repo
from app.domain.ai_code_events.line_extractor import extract_added_lines
from app.domain.ai_code_matching import batch_match_and_mark_ai_lines
from app.utils import Normalizer


@dataclass(frozen=True)
class RecalculateSummary:
    """描述一次 AI 历史重算的执行结果。"""

    scanned_commits: int
    updated_commits: int
    rebuilt_records: int
    rebuilt_lines: int
    matched_lines: int


def _iter_commit_batches(commits: list[CommitStat], batch_size: int) -> list[list[CommitStat]]:
    """按批次切分待重算的 commit 列表。"""
    return [commits[index:index + batch_size] for index in range(0, len(commits), batch_size)]


def _select_commits_for_recalculation(
    session: Session,
    *,
    start: datetime | None,
    end: datetime | None,
    repo_id: int | None,
    user_id: int | None,
) -> list[CommitStat]:
    """查询指定条件下待重算的 commit。"""
    stmt = select(CommitStat).where(CommitStat.is_deleted == False)
    if start is not None:
        stmt = stmt.where(CommitStat.committed_at >= start)
    if end is not None:
        stmt = stmt.where(CommitStat.committed_at < end)
    if repo_id is not None:
        stmt = stmt.where(CommitStat.repo_id == repo_id)
    if user_id is not None:
        stmt = stmt.where(CommitStat.user_id == user_id)
    stmt = stmt.order_by(CommitStat.committed_at.asc(), CommitStat.id.asc())
    return list(session.execute(stmt).scalars().all())


def _load_repo_url_map(session: Session, repo_ids: set[int]) -> dict[int, str]:
    """加载仓库 ID 到标准化 repo_url 的映射。"""
    if not repo_ids:
        return {}

    stmt = select(Repo).where(Repo.id.in_(repo_ids))
    repo_map: dict[int, str] = {}
    for repo in session.execute(stmt).scalars():
        repo_map[repo.id] = Normalizer.repo_url(repo.web_url) or ""
    return repo_map


def _select_ai_records_for_recalculation(
    session: Session,
    *,
    commits: list[CommitStat],
    days_window: int,
) -> list[AICodeRecord]:
    """查询与待重算 commit 范围相关的 AI 记录。"""
    if not commits:
        return []

    repo_url_map = _load_repo_url_map(session, {commit.repo_id for commit in commits})
    commit_keys = {
        (commit.user_id, repo_url_map.get(commit.repo_id, ""))
        for commit in commits
        if repo_url_map.get(commit.repo_id, "")
    }
    if not commit_keys:
        return []

    min_commit_time = min(commit.committed_at for commit in commits)
    max_commit_time = max(commit.committed_at for commit in commits)
    window_start = min_commit_time - timedelta(days=days_window)

    stmt = (
        select(AICodeRecord)
        .join(Repo, AICodeRecord.repo_id == Repo.id)
        .where(
            AICodeRecord.repo_id.is_not(None),
            AICodeRecord.timestamp >= window_start,
            AICodeRecord.timestamp <= max_commit_time,
        )
    )

    records: list[AICodeRecord] = []
    for record in session.execute(stmt).scalars().all():
        if record.user_id is None or record.repo is None:
            continue
        repo_url = Normalizer.repo_url(record.repo.web_url) or ""
        if (record.user_id, repo_url) in commit_keys:
            records.append(record)
    return records


def rebuild_ai_code_lines(
    session: Session,
    *,
    records: list[AICodeRecord],
) -> tuple[int, int]:
    """根据 AI 事件原始 diff 重建 ai_code_lines 并重置状态。"""
    if not records:
        return 0, 0

    record_ids = [record.id for record in records]
    session.execute(delete(AICodeLine).where(AICodeLine.record_id.in_(record_ids)))

    rebuilt_lines = 0
    for record in records:
        added_lines = extract_added_lines(record.diff_content)
        record.lines_added_total = len(added_lines)
        record.status = "pending"
        for line_number, line_content in enumerate(added_lines, start=1):
            session.add(
                AICodeLine(
                    record_id=record.id,
                    line_number=line_number,
                    line_content=line_content,
                    line_content_normalized=Normalizer.code_line(line_content),
                )
            )
            rebuilt_lines += 1

    session.flush()
    return len(records), rebuilt_lines


def recalculate_ai_code_history(
    session: Session,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    repo_id: int | None = None,
    user_id: int | None = None,
    batch_size: int = 100,
    days_window: int = 30,
    dry_run: bool = False,
) -> RecalculateSummary:
    """按筛选条件重算历史 commit 的 AI 代码行数。"""
    if batch_size <= 0:
        raise ValueError("batch_size must be greater than 0")
    if start is not None and end is not None and start >= end:
        raise ValueError("start must be earlier than end")

    commits = _select_commits_for_recalculation(
        session,
        start=start,
        end=end,
        repo_id=repo_id,
        user_id=user_id,
    )
    if not commits:
        return RecalculateSummary(0, 0, 0, 0, 0)

    ai_records = _select_ai_records_for_recalculation(
        session,
        commits=commits,
        days_window=days_window,
    )
    rebuilt_records, rebuilt_lines = rebuild_ai_code_lines(session, records=ai_records)

    for commit in commits:
        commit.ai_generated_lines = 0

    matched_lines = 0
    updated_commits = 0
    for commit_batch in _iter_commit_batches(commits, batch_size):
        commits_with_diffs = [
            (commit, commit.diff_content or "")
            for commit in commit_batch
            if commit.diff_content
        ]
        if not commits_with_diffs:
            continue

        match_results = batch_match_and_mark_ai_lines(
            session,
            commits_with_diffs,
            days_window=days_window,
        )
        for commit in commit_batch:
            new_value = int(match_results.get(commit.id, 0))
            commit.ai_generated_lines = new_value
            if new_value > 0:
                updated_commits += 1
            matched_lines += new_value

    if dry_run:
        session.rollback()
    else:
        session.flush()

    return RecalculateSummary(
        scanned_commits=len(commits),
        updated_commits=updated_commits,
        rebuilt_records=rebuilt_records,
        rebuilt_lines=rebuilt_lines,
        matched_lines=matched_lines,
    )
