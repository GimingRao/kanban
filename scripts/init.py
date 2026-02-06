from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import logging

from app.core.config import get_settings
from app.domain.scheduler.service import _run_for_repo, run_backfill_for_repo


def _configure_logging(settings) -> None:
    """初始化脚本日志配置。"""
    logging_settings = getattr(settings, "logging", None)
    level = getattr(logging_settings, "level", "INFO") if logging_settings else "INFO"
    fmt = (
        getattr(logging_settings, "format", "%(asctime)s - %(levelname)s - %(message)s")
        if logging_settings
        else "%(asctime)s - %(levelname)s - %(message)s"
    )
    logging.basicConfig(level=level, format=fmt)


def _parse_args() -> argparse.Namespace:
    """解析回补参数。"""
    parser = argparse.ArgumentParser(description="GitLab 历史 commit 回补脚本")
    parser.add_argument(
        "--since",
        type=str,
        default=None,
        help="回补起点（ISO8601，例如 2025-01-01T00:00:00+08:00）",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=365,
        help="未传 --since 时，默认回补最近 N 天（默认 365）",
    )
    parser.add_argument(
        "--update-state",
        action="store_true",
        help="是否回写 JobState（默认不回写）",
    )
    return parser.parse_args()


def _resolve_since(since_raw: str | None, days: int) -> datetime:
    """解析回补起点时间，统一为 UTC。"""
    if since_raw:
        normalized = since_raw.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    safe_days = max(days, 1)
    return datetime.now(timezone.utc) - timedelta(days=safe_days)


def main() -> None:
    """执行历史回补入口。"""
    args = _parse_args()
    settings = get_settings()
    _configure_logging(settings)
    since = _resolve_since(args.since, args.days)

    repos = settings.repos
    if not repos:
        logging.warning("no repos configured; nothing to backfill")
        return

    for repo in repos:
        try:
            logging.info(
                "backfill start repo=%s since=%s update_state=%s",
                repo.name,
                since.isoformat(),
                args.update_state,
            )
            if args.update_state:
                _run_for_repo(repo, since_override=since, update_state=True)
            else:
                run_backfill_for_repo(repo, since=since)
            logging.info("backfill done repo=%s", repo.name)
        except Exception:
            logging.exception("backfill failed repo=%s", repo.name)


if __name__ == "__main__":
    main()
