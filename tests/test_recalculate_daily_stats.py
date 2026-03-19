from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import CommitStat, DailyStat, Repo, User
from app.domain.processor import rebuild_daily_stats_from_commit_stats

TEST_DATABASE_URL = "sqlite:///./test_recalculate_daily_stats.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def test_rebuild_daily_stats_from_commit_stats_replaces_manual_daily_rows() -> None:
    """应按 commit_stats 重新生成 daily_stats，并清理手工改坏的数据。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        user = User(git_name="alice")
        repo = Repo(
            repo_key="group/repo-one",
            name="group/repo-one",
            web_url="https://example.com/group/repo-one",
        )
        session.add_all([user, repo])
        session.flush()

        session.add_all(
            [
                CommitStat(
                    repo_id=repo.id,
                    user_id=user.id,
                    commit_url="https://example.com/group/repo-one/-/commit/1",
                    patch_fingerprint="fp-1",
                    committed_at=datetime(2026, 3, 10, 9, 0, 0),
                    additions=10,
                    files_changed=1,
                    message="feat: one",
                    diff_content="",
                ),
                CommitStat(
                    repo_id=repo.id,
                    user_id=user.id,
                    commit_url="https://example.com/group/repo-one/-/commit/2",
                    patch_fingerprint="fp-2",
                    committed_at=datetime(2026, 3, 10, 12, 0, 0),
                    additions=5,
                    files_changed=1,
                    message="feat: two",
                    diff_content="",
                ),
                CommitStat(
                    repo_id=repo.id,
                    user_id=user.id,
                    commit_url="https://example.com/group/repo-one/-/commit/3",
                    patch_fingerprint="fp-3",
                    committed_at=datetime(2026, 3, 11, 8, 0, 0),
                    additions=8,
                    files_changed=1,
                    message="feat: three",
                    diff_content="",
                ),
            ]
        )
        session.add(
            DailyStat(
                repo_id=repo.id,
                user_id=user.id,
                day=date(2026, 3, 10),
                added=999,
                commits_count=99,
            )
        )
        session.commit()

        summary = rebuild_daily_stats_from_commit_stats(session)
        session.commit()

        rows = session.execute(select(DailyStat).order_by(DailyStat.day.asc())).scalars().all()

        assert summary.scanned_commits == 3
        assert summary.deleted_rows == 1
        assert summary.rebuilt_rows == 2
        assert len(rows) == 2
        assert rows[0].day == date(2026, 3, 10)
        assert rows[0].added == 15
        assert rows[0].commits_count == 2
        assert rows[1].day == date(2026, 3, 11)
        assert rows[1].added == 8
        assert rows[1].commits_count == 1
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_rebuild_daily_stats_from_commit_stats_honors_time_window() -> None:
    """限定时间窗口时，只应重算指定日期范围内的数据。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        user = User(git_name="bob")
        repo = Repo(
            repo_key="group/repo-two",
            name="group/repo-two",
            web_url="https://example.com/group/repo-two",
        )
        session.add_all([user, repo])
        session.flush()

        session.add_all(
            [
                CommitStat(
                    repo_id=repo.id,
                    user_id=user.id,
                    commit_url="https://example.com/group/repo-two/-/commit/1",
                    patch_fingerprint="fp-a",
                    committed_at=datetime(2026, 3, 9, 9, 0, 0),
                    additions=3,
                    files_changed=1,
                    message="before",
                    diff_content="",
                ),
                CommitStat(
                    repo_id=repo.id,
                    user_id=user.id,
                    commit_url="https://example.com/group/repo-two/-/commit/2",
                    patch_fingerprint="fp-b",
                    committed_at=datetime(2026, 3, 10, 9, 0, 0),
                    additions=7,
                    files_changed=1,
                    message="inside",
                    diff_content="",
                ),
            ]
        )
        session.add_all(
            [
                DailyStat(
                    repo_id=repo.id,
                    user_id=user.id,
                    day=date(2026, 3, 9),
                    added=100,
                    commits_count=10,
                ),
                DailyStat(
                    repo_id=repo.id,
                    user_id=user.id,
                    day=date(2026, 3, 10),
                    added=200,
                    commits_count=20,
                ),
            ]
        )
        session.commit()

        summary = rebuild_daily_stats_from_commit_stats(
            session,
            start=datetime(2026, 3, 10, 0, 0, 0),
            end=datetime(2026, 3, 11, 0, 0, 0),
        )
        session.commit()

        rows = session.execute(select(DailyStat).order_by(DailyStat.day.asc())).scalars().all()

        assert summary.scanned_commits == 1
        assert summary.deleted_rows == 1
        assert summary.rebuilt_rows == 1
        assert len(rows) == 2
        assert rows[0].day == date(2026, 3, 9)
        assert rows[0].added == 100
        assert rows[0].commits_count == 10
        assert rows[1].day == date(2026, 3, 10)
        assert rows[1].added == 7
        assert rows[1].commits_count == 1
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
