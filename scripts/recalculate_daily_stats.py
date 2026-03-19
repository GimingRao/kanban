from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.domain.processor import rebuild_daily_stats_from_commit_stats


def _parse_datetime(value: str) -> datetime:
    """解析命令行传入的时间参数。"""
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid datetime: {value}") from exc


def build_argument_parser() -> argparse.ArgumentParser:
    """构建 DailyStat 重算脚本的命令行参数。"""
    parser = argparse.ArgumentParser(description="按 commit_stats 重算 daily_stats")
    parser.add_argument("--config", default="config/settings.yaml", help="配置文件路径")
    parser.add_argument("--repo-id", type=int, default=None, help="可选的仓库 ID 过滤")
    parser.add_argument("--user-id", type=int, default=None, help="可选的用户 ID 过滤")
    parser.add_argument("--start", type=_parse_datetime, default=None, help="可选的开始时间，ISO-8601 格式")
    parser.add_argument("--end", type=_parse_datetime, default=None, help="可选的结束时间，ISO-8601 格式")
    parser.add_argument("--dry-run", action="store_true", help="只演练不提交数据库")
    return parser


def main() -> int:
    """执行 DailyStat 全量重算脚本。"""
    parser = build_argument_parser()
    args = parser.parse_args()

    settings = get_settings(args.config)
    engine = create_engine(settings.database.dsn, future=True)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    with session_factory() as session:
        summary = rebuild_daily_stats_from_commit_stats(
            session,
            repo_id=args.repo_id,
            user_id=args.user_id,
            start=args.start,
            end=args.end,
        )
        if args.dry_run:
            session.rollback()
        else:
            session.commit()

    print(
        "recalculate_daily_stats "
        f"scanned_commits={summary.scanned_commits} "
        f"deleted_rows={summary.deleted_rows} "
        f"rebuilt_rows={summary.rebuilt_rows} "
        f"dry_run={args.dry_run}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
