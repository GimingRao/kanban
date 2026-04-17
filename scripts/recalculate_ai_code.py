from __future__ import annotations

import argparse
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.domain.ai_code_recalculation import recalculate_ai_code_history


def _parse_datetime(value: str) -> datetime:
    """解析命令行传入的时间参数。"""
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid datetime: {value}") from exc


def build_argument_parser() -> argparse.ArgumentParser:
    """构建历史 AI 重算脚本的命令行参数。"""
    parser = argparse.ArgumentParser(description="按筛选条件重算历史 AI 代码行数")
    parser.add_argument("--config", default="config/settings.yaml", help="配置文件路径")
    parser.add_argument("--start", type=_parse_datetime, help="可选开始时间，ISO-8601 格式")
    parser.add_argument("--end", type=_parse_datetime, help="可选结束时间，ISO-8601 格式")
    parser.add_argument("--repo-id", type=int, default=None, help="可选的仓库 ID 过滤")
    parser.add_argument("--user-id", type=int, default=None, help="可选的用户 ID 过滤")
    parser.add_argument("--batch-size", type=int, default=100, help="每批处理的 commit 数量")
    parser.add_argument("--days-window", type=int, default=30, help="AI 事件回溯匹配窗口，单位天")
    parser.add_argument("--dry-run", action="store_true", help="只演练不提交数据库")
    return parser


def main() -> int:
    """执行历史 AI 代码重算脚本。"""
    parser = build_argument_parser()
    args = parser.parse_args()

    settings = get_settings(args.config)
    engine = create_engine(settings.database.dsn, future=True)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    with session_factory() as session:
        summary = recalculate_ai_code_history(
            session,
            start=args.start,
            end=args.end,
            repo_id=args.repo_id,
            user_id=args.user_id,
            batch_size=args.batch_size,
            days_window=args.days_window,
            dry_run=args.dry_run,
        )
        if args.dry_run:
            session.rollback()
        else:
            session.commit()

    print(
        "recalculate_ai_code "
        f"scanned_commits={summary.scanned_commits} "
        f"updated_commits={summary.updated_commits} "
        f"rebuilt_records={summary.rebuilt_records} "
        f"rebuilt_lines={summary.rebuilt_lines} "
        f"matched_lines={summary.matched_lines} "
        f"dry_run={args.dry_run}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
