from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import RepoConfig, get_settings
from app.core.db import get_session_factory
from app.core.models import JobState, Repo
from app.domain.collector.gitlab import GitLabClient
from app.domain.collector.service import collect_commits_for_branches, merge_branch_stats
from app.domain.processor.service import process_commit_stats

DEFAULT_SINCE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _get_or_create_repo(session: Session, repo_config: RepoConfig) -> Repo:
    """获取或创建仓库记录。"""
    stmt = select(Repo).where(Repo.repo_key == repo_config.name)
    repo = session.execute(stmt).scalars().first()
    if repo is None:
        repo = Repo(repo_key=repo_config.name, name=repo_config.name, web_url=repo_config.web_url)
        session.add(repo)
        session.flush()
    return repo


def _get_or_create_state(session: Session, repo_id: int, branch: str) -> JobState:
    """获取或创建分支采集游标。"""
    stmt = select(JobState).where(JobState.repo_id == repo_id, JobState.branch == branch)
    state = session.execute(stmt).scalars().first()
    if state is None:
        state = JobState(repo_id=repo_id, branch=branch)
        session.add(state)
        session.flush()
    return state


def _run_for_repo(
    repo_config: RepoConfig,
    *,
    since_override: datetime | None = None,
    update_state: bool = True,
) -> None:
    """执行单仓库的采集或回填流程。"""
    client = GitLabClient(repo_config.token, repo_config.web_url)
    project_id = client.get_project_id(repo_config.web_url)

    session_factory = get_session_factory()
    with session_factory() as session:
        repo = _get_or_create_repo(session, repo_config)
        since_by_branch: dict[str, str | None] = {}
        states: dict[str, JobState] = {}

        for branch in repo_config.branches:
            state = _get_or_create_state(session, repo.id, branch)
            states[branch] = state
            if since_override is not None:
                since_by_branch[branch] = since_override.isoformat()
            else:
                since_by_branch[branch] = state.last_commit_time.isoformat() if state.last_commit_time else DEFAULT_SINCE.isoformat()

        stats_by_branch = collect_commits_for_branches(
            project_id,
            repo.id,
            since_by_branch,
            repo_config.branches,
            client,
            session,
        )
        process_commit_stats(session, merge_branch_stats(stats_by_branch))

        if update_state:
            for branch, branch_stats in stats_by_branch.items():
                if not branch_stats:
                    continue
                latest_item = max(branch_stats, key=lambda item: item["committed_at"])
                state = states[branch]
                state.last_commit_time = latest_item["committed_at"]
                state.last_commit_url = latest_item["commit_url"]
                state.updated_at = datetime.utcnow()

        session.commit()


def run_backfill_for_repo(repo_config: RepoConfig, *, since: datetime) -> None:
    """执行历史回填，但不推进 JobState。"""
    _run_for_repo(repo_config, since_override=since, update_state=False)


def _configure_logging(settings: object) -> None:
    """初始化日志配置。"""
    logging_settings = getattr(settings, "logging", None)
    level = getattr(logging_settings, "level", "INFO") if logging_settings else "INFO"
    fmt = getattr(logging_settings, "format", "%(asctime)s - %(levelname)s - %(message)s") if logging_settings else "%(asctime)s - %(levelname)s - %(message)s"
    logging.basicConfig(level=level, format=fmt)


def _parse_args() -> argparse.Namespace:
    """解析回填脚本参数。"""
    parser = argparse.ArgumentParser(description="GitLab 历史 commit 回填脚本")
    parser.add_argument("--since", type=str, default=None, help="回填起点，使用 ISO8601 格式")
    parser.add_argument("--days", type=int, default=365, help="未传 --since 时默认回填最近 N 天")
    parser.add_argument("--update-state", action="store_true", help="是否回写 JobState")
    return parser.parse_args()


def _resolve_since(since_raw: str | None, days: int) -> datetime:
    """解析回填起点并统一转换为 UTC。"""
    if since_raw:
        normalized = since_raw.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return datetime.now(timezone.utc) - timedelta(days=max(days, 1))


def main() -> None:
    """脚本入口。"""
    args = _parse_args()
    settings = get_settings()
    _configure_logging(settings)
    since = _resolve_since(args.since, args.days)

    if not settings.repos:
        logging.warning("no repos configured; nothing to backfill")
        return

    for repo in settings.repos:
        try:
            logging.info("backfill start repo=%s since=%s update_state=%s", repo.name, since.isoformat(), args.update_state)
            if args.update_state:
                _run_for_repo(repo, since_override=since, update_state=True)
            else:
                run_backfill_for_repo(repo, since=since)
            logging.info("backfill done repo=%s", repo.name)
        except Exception:
            logging.exception("backfill failed repo=%s", repo.name)


if __name__ == "__main__":
    main()
