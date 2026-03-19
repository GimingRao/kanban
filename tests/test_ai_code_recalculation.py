from __future__ import annotations

from datetime import datetime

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
