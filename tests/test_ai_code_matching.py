from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import AICodeLine, AICodeRecord, Repo, User
from app.domain.ai_code_matching.matcher import (
    _batch_query_ai_lines,
    _extract_added_lines_from_diff,
    _file_path_matches,
    _match_commit_lines_with_ai,
)

TEST_DATABASE_URL = "sqlite:///./test_ai_code_matching.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def test_extract_added_lines_from_diff_ignores_headers_and_blanks() -> None:
    diff_text = "\n".join(
        [
            "--- a/main.py",
            "+++ b/main.py",
            "@@ -1,1 +1,3 @@",
            "+print('x')",
            "+",
            "+    y = 1",
        ]
    )
    assert _extract_added_lines_from_diff(diff_text) == ["print('x')", "    y = 1"]


def test_match_commit_lines_with_ai_matches_tab_space_equivalent_line() -> None:
    commit = SimpleNamespace(commit_url="abc12345")
    commit_diff = "@@ -1,0 +1,1\n+\tfoo()"
    ai_lines = [
        AICodeLine(
            id=1,
            record_id=1,
            line_number=1,
            line_content="    foo()",
            line_content_normalized="    foo()",
        )
    ]
    assert _match_commit_lines_with_ai(commit, commit_diff, ai_lines) == {1}


def test_match_commit_lines_with_ai_does_not_double_count_same_ai_line() -> None:
    commit = SimpleNamespace(commit_url="def67890")
    commit_diff = "@@ -1,0 +1,2\n+foo\n+foo"
    ai_lines = [
        AICodeLine(
            id=99,
            record_id=1,
            line_number=1,
            line_content="foo",
            line_content_normalized="foo",
        )
    ]
    assert _match_commit_lines_with_ai(commit, commit_diff, ai_lines) == {99}


def test_file_path_matches_when_git_path_has_extra_prefix() -> None:
    assert _file_path_matches("apps/backend/src/main.py", "src/main.py")


def test_file_path_matches_rejects_non_suffix_match() -> None:
    assert not _file_path_matches("apps/backend/src/main.py", "other/main.py")


def test_batch_query_ai_lines_filters_by_repo_url() -> None:
    """验证 AI 代码行查询会按 repo_url 收敛候选范围。"""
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

        matched_record = AICodeRecord(
            event_id="evt-1",
            ai_tool="claude",
            timestamp=datetime.utcnow(),
            repo_id=repo.id,
            user_id=user.id,
            file_path="src/main.py",
            diff_content="+print(1)",
            lines_added_total=1,
            status="pending",
        )
        other_record = AICodeRecord(
            event_id="evt-2",
            ai_tool="claude",
            timestamp=datetime.utcnow(),
            repo_id=None,
            user_id=user.id,
            file_path="src/main.py",
            diff_content="+print(2)",
            lines_added_total=1,
            status="pending",
        )
        session.add_all([matched_record, other_record])
        session.flush()

        session.add_all(
            [
                AICodeLine(
                    record_id=matched_record.id,
                    line_number=1,
                    line_content="print(1)",
                    line_content_normalized="print(1)",
                ),
                AICodeLine(
                    record_id=other_record.id,
                    line_number=1,
                    line_content="print(2)",
                    line_content_normalized="print(2)",
                ),
            ]
        )
        session.commit()

        ai_lines = _batch_query_ai_lines(
            session,
            user_id=user.id,
            repo_url="https://example.com/group/repo-one",
            file_paths={"src/main.py"},
            window_start=datetime(2000, 1, 1),
            window_end=datetime.utcnow(),
        )

        assert len(ai_lines) == 1
        assert ai_lines[0].record.repo_id == repo.id
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_batch_query_ai_lines_uses_user_id_instead_of_worker_id() -> None:
    """验证同人匹配使用 user_id，不再依赖 AI 记录里的 worker_id。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        user = User(git_name="alice", worker_id="001508")
        other_user = User(git_name="bob", worker_id="009999")
        repo = Repo(
            repo_key="group/repo-one",
            name="group/repo-one",
            web_url="https://example.com/group/repo-one",
        )
        session.add_all([user, other_user, repo])
        session.flush()

        matched_record = AICodeRecord(
            event_id="evt-user-match",
            ai_tool="claude",
            timestamp=datetime.utcnow(),
            repo_id=repo.id,
            user_id=user.id,
            file_path="src/main.py",
            diff_content="+print(1)",
            lines_added_total=1,
            status="pending",
        )
        other_record = AICodeRecord(
            event_id="evt-other-user",
            ai_tool="claude",
            timestamp=datetime.utcnow(),
            repo_id=repo.id,
            user_id=other_user.id,
            file_path="src/main.py",
            diff_content="+print(2)",
            lines_added_total=1,
            status="pending",
        )
        session.add_all([matched_record, other_record])
        session.flush()

        session.add_all(
            [
                AICodeLine(
                    record_id=matched_record.id,
                    line_number=1,
                    line_content="print(1)",
                    line_content_normalized="print(1)",
                ),
                AICodeLine(
                    record_id=other_record.id,
                    line_number=1,
                    line_content="print(2)",
                    line_content_normalized="print(2)",
                ),
            ]
        )
        session.commit()

        ai_lines = _batch_query_ai_lines(
            session,
            user_id=user.id,
            repo_url="https://example.com/group/repo-one",
            file_paths={"src/main.py"},
            window_start=datetime(2000, 1, 1),
            window_end=datetime.utcnow(),
        )

        assert len(ai_lines) == 1
        assert ai_lines[0].record.user_id == user.id
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
