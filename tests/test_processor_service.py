from __future__ import annotations

from datetime import datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import AICodeLine, AICodeRecord, CommitStat, Repo, User
from app.domain.processor.service import process_commit_stats

TEST_DATABASE_URL = "sqlite:///./test_processor_service.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def test_process_commit_stats_falls_back_to_recalculation_when_initial_match_is_zero(
    monkeypatch,
) -> None:
    """验证首轮 AI 匹配漏写时，会触发窄范围重算补齐提交的 AI 行数。"""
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
            event_id="evt-processor-1",
            ai_tool="cursor",
            timestamp=datetime(2026, 3, 20, 9, 0, 0),
            repo_id=repo.id,
            user_id=user.id,
            file_path="src/main.py",
            diff_content="print('hello')",
            lines_added_total=1,
            status="pending",
        )
        session.add(ai_record)
        session.flush()
        session.add(
            AICodeLine(
                record_id=ai_record.id,
                line_number=1,
                line_content="print('hello')",
                line_content_normalized="print('hello')",
            )
        )
        session.commit()

        def fake_batch_match_and_mark_ai_lines(
            db_session: Session,
            commits_with_diffs: list[tuple[CommitStat, str]],
            days_window: int,
        ) -> dict[int, int]:
            """模拟首轮匹配未命中，触发后续重算兜底。"""
            del db_session, commits_with_diffs, days_window
            return {}

        def fake_recalculate_ai_code_history(
            db_session: Session,
            *,
            start: datetime,
            end: datetime,
            repo_id: int | None = None,
            batch_size: int = 100,
            days_window: int = 30,
            dry_run: bool = False,
        ):
            """模拟重算过程会把目标 commit 的 AI 行数补写回来。"""
            del start, end, batch_size, days_window, dry_run
            commit = db_session.execute(
                select(CommitStat).where(CommitStat.repo_id == repo_id)
            ).scalar_one()
            commit.ai_generated_lines = 1

            class _Summary:
                """提供最小化的重算结果占位对象。"""

                scanned_commits = 1
                updated_commits = 1
                rebuilt_records = 1
                rebuilt_lines = 1
                matched_lines = 1

            return _Summary()

        monkeypatch.setattr(
            "app.domain.processor.service.batch_match_and_mark_ai_lines",
            fake_batch_match_and_mark_ai_lines,
        )
        monkeypatch.setattr(
            "app.domain.processor.service.recalculate_ai_code_history",
            fake_recalculate_ai_code_history,
        )

        process_commit_stats(
            session,
            [
                {
                    "repo_id": repo.id,
                    "user_id": user.id,
                    "commit_url": "https://example.com/group/repo-one/-/commit/abc123",
                    "patch_fingerprint": "fp-processor-1",
                    "committed_at": datetime(2026, 3, 20, 10, 0, 0),
                    "additions": 1,
                    "files_changed": 1,
                    "message": "feat: add hello",
                    "diff": "--- a/src/main.py\n+++ b/src/main.py\n+print('hello')",
                }
            ],
        )
        session.commit()

        stored_commit = session.execute(select(CommitStat)).scalar_one()
        assert stored_commit.ai_generated_lines == 1
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
