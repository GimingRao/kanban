from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import AICodeRecord, CommitStat, Repo, User
from app.domain.ai_code_recalculation.service import recalculate_ai_code_history

TEST_DATABASE_URL = "sqlite:///./test_ai_code_recalculation.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def test_recalculate_ai_code_history_rebuilds_ai_lines_and_updates_commit() -> None:
    """验证历史重算会重建 AI 行缓存并回写 commit 的 AI 行数。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        user = User(git_name="alice", worker_id="001508")
        repo = Repo(
            repo_key="group/repo-one",
            name="group/repo-one",
            web_url="https://example.com/group/repo-one",
        )
        session.add_all([user, repo])
        session.flush()

        ai_record = AICodeRecord(
            event_id="evt-recalc-1",
            ai_tool="claude",
            timestamp=datetime(2026, 2, 10, 9, 0, 0),
            repo_id=repo.id,
            user_id=user.id,
            file_path="src/main.py",
            diff_content="print('hello')",
            lines_added_total=1,
            status="fully_matched",
        )
        commit = CommitStat(
            repo_id=repo.id,
            user_id=user.id,
            commit_url="https://example.com/group/repo-one/-/commit/abc123",
            patch_fingerprint="fp-recalc-1",
            committed_at=datetime(2026, 2, 10, 10, 0, 0),
            additions=1,
            files_changed=1,
            message="feat: add hello",
            diff_content="--- a/src/main.py\n+++ b/src/main.py\n+print('hello')",
            ai_generated_lines=0,
        )
        session.add_all([ai_record, commit])
        session.commit()

        summary = recalculate_ai_code_history(
            session,
            start=datetime(2026, 2, 10, 0, 0, 0),
            end=datetime(2026, 2, 11, 0, 0, 0),
            batch_size=50,
            days_window=30,
        )
        session.commit()

        refreshed_commit = session.execute(
            select(CommitStat).where(CommitStat.id == commit.id)
        ).scalar_one()
        refreshed_record = session.execute(
            select(AICodeRecord).where(AICodeRecord.id == ai_record.id)
        ).scalar_one()

        assert summary.scanned_commits == 1
        assert summary.updated_commits == 1
        assert summary.rebuilt_records == 1
        assert summary.rebuilt_lines == 1
        assert summary.matched_lines == 1
        assert refreshed_commit.ai_generated_lines == 1
        assert refreshed_record.status == "fully_matched"
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_recalculate_ai_code_history_filters_by_user_id() -> None:
    """验证可按指定用户重算。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        target_user = User(git_name="alice", worker_id="001508")
        other_user = User(git_name="bob", worker_id="001509")
        repo = Repo(
            repo_key="group/repo-one",
            name="group/repo-one",
            web_url="https://example.com/group/repo-one",
        )
        session.add_all([target_user, other_user, repo])
        session.flush()

        target_record = AICodeRecord(
            event_id="evt-recalc-target",
            ai_tool="claude",
            timestamp=datetime(2026, 2, 10, 9, 0, 0),
            repo_id=repo.id,
            user_id=target_user.id,
            file_path="src/main.py",
            diff_content="print('hello')",
            lines_added_total=1,
            status="fully_matched",
        )
        other_record = AICodeRecord(
            event_id="evt-recalc-other",
            ai_tool="claude",
            timestamp=datetime(2026, 2, 10, 9, 30, 0),
            repo_id=repo.id,
            user_id=other_user.id,
            file_path="src/other.py",
            diff_content="print('other')",
            lines_added_total=1,
            status="fully_matched",
        )
        target_commit = CommitStat(
            repo_id=repo.id,
            user_id=target_user.id,
            commit_url="https://example.com/group/repo-one/-/commit/user-target",
            patch_fingerprint="fp-recalc-target",
            committed_at=datetime(2026, 2, 10, 10, 0, 0),
            additions=1,
            files_changed=1,
            message="feat: target user",
            diff_content="--- a/src/main.py\n+++ b/src/main.py\n+print('hello')",
            ai_generated_lines=0,
        )
        other_commit = CommitStat(
            repo_id=repo.id,
            user_id=other_user.id,
            commit_url="https://example.com/group/repo-one/-/commit/user-other",
            patch_fingerprint="fp-recalc-other",
            committed_at=datetime(2026, 2, 10, 10, 5, 0),
            additions=1,
            files_changed=1,
            message="feat: other user",
            diff_content="--- a/src/other.py\n+++ b/src/other.py\n+print('other')",
            ai_generated_lines=0,
        )
        session.add_all([target_record, other_record, target_commit, other_commit])
        session.commit()

        summary = recalculate_ai_code_history(
            session,
            user_id=target_user.id,
            batch_size=50,
            days_window=30,
        )
        session.commit()

        refreshed_target_commit = session.execute(
            select(CommitStat).where(CommitStat.id == target_commit.id)
        ).scalar_one()
        refreshed_other_commit = session.execute(
            select(CommitStat).where(CommitStat.id == other_commit.id)
        ).scalar_one()

        assert summary.scanned_commits == 1
        assert summary.updated_commits == 1
        assert summary.rebuilt_records == 1
        assert summary.rebuilt_lines == 1
        assert summary.matched_lines == 1
        assert refreshed_target_commit.ai_generated_lines == 1
        assert refreshed_other_commit.ai_generated_lines == 0
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_recalculate_ai_code_history_supports_missing_time_bounds() -> None:
    """验证不传 start/end 也可以执行重算。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        user = User(git_name="alice", worker_id="001508")
        repo = Repo(
            repo_key="group/repo-two",
            name="group/repo-two",
            web_url="https://example.com/group/repo-two",
        )
        session.add_all([user, repo])
        session.flush()

        ai_record = AICodeRecord(
            event_id="evt-recalc-no-bounds",
            ai_tool="claude",
            timestamp=datetime(2026, 3, 1, 8, 0, 0),
            repo_id=repo.id,
            user_id=user.id,
            file_path="src/app.py",
            diff_content="print('bounded')",
            lines_added_total=1,
            status="fully_matched",
        )
        commit = CommitStat(
            repo_id=repo.id,
            user_id=user.id,
            commit_url="https://example.com/group/repo-two/-/commit/no-bounds",
            patch_fingerprint="fp-recalc-no-bounds",
            committed_at=datetime(2026, 3, 1, 9, 0, 0),
            additions=1,
            files_changed=1,
            message="feat: no bounds",
            diff_content="--- a/src/app.py\n+++ b/src/app.py\n+print('bounded')",
            ai_generated_lines=0,
        )
        session.add_all([ai_record, commit])
        session.commit()

        summary = recalculate_ai_code_history(
            session,
            repo_id=repo.id,
            batch_size=50,
            days_window=30,
        )
        session.commit()

        refreshed_commit = session.execute(
            select(CommitStat).where(CommitStat.id == commit.id)
        ).scalar_one()

        assert summary.scanned_commits == 1
        assert summary.updated_commits == 1
        assert summary.rebuilt_records == 1
        assert summary.rebuilt_lines == 1
        assert summary.matched_lines == 1
        assert refreshed_commit.ai_generated_lines == 1
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_recalculate_ai_code_history_rejects_invalid_time_range_only_when_both_bounds_exist() -> None:
    """验证只有 start/end 同时存在且逆序时才报错。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        with pytest.raises(ValueError, match="start must be earlier than end"):
            recalculate_ai_code_history(
                session,
                start=datetime(2026, 2, 11, 0, 0, 0),
                end=datetime(2026, 2, 10, 0, 0, 0),
            )

        summary_with_start_only = recalculate_ai_code_history(
            session,
            start=datetime(2026, 2, 11, 0, 0, 0),
        )
        summary_with_end_only = recalculate_ai_code_history(
            session,
            end=datetime(2026, 2, 10, 0, 0, 0),
        )

        assert summary_with_start_only.scanned_commits == 0
        assert summary_with_end_only.scanned_commits == 0
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
