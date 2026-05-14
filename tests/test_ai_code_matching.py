from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import AICodeLine, AICodeRecord, CommitStat, Repo, User
from app.domain.ai_code_matching.matcher import (
    _batch_query_ai_lines,
    _extract_added_lines_by_file,
    _extract_added_lines_from_diff,
    _file_path_matches,
    _match_commit_lines_with_ai,
    batch_match_and_mark_ai_lines,
)
from app.utils.normalizers import Normalizer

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
            line_content_normalized="foo()",
        )
    ]
    assert _match_commit_lines_with_ai(commit, commit_diff, ai_lines).matched_ai_line_ids == {1}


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
    assert _match_commit_lines_with_ai(commit, commit_diff, ai_lines).matched_ai_line_ids == {99}


def test_file_path_matches_when_git_path_has_extra_prefix() -> None:
    assert _file_path_matches("apps/backend/src/main.py", "src/main.py")


def test_file_path_matches_accepts_same_file_name_under_different_paths() -> None:
    assert _file_path_matches("apps/backend/src/main.py", "other/main.py")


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


def test_batch_match_and_mark_ai_lines_supports_mixed_timezone_datetimes() -> None:
    """验证 AI 匹配可兼容带时区提交时间与无时区 AI 记录时间混用场景。"""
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
            event_id="evt-mixed-timezone",
            ai_tool="claude",
            timestamp=datetime(2026, 3, 20, 3, 20, 0),
            repo_id=repo.id,
            user_id=user.id,
            file_path="src/main.py",
            diff_content="+print(1)",
            lines_added_total=1,
            status="pending",
        )
        session.add(ai_record)
        session.flush()
        session.add(
            AICodeLine(
                record_id=ai_record.id,
                line_number=1,
                line_content="print(1)",
                line_content_normalized="print(1)",
            )
        )

        commit = CommitStat(
            repo_id=repo.id,
            user_id=user.id,
            commit_url="https://example.com/group/repo-one/-/commit/abc123",
            patch_fingerprint="fp-mixed-timezone",
            committed_at=datetime(2026, 3, 20, 11, 30, 0, tzinfo=timezone.utc).astimezone(
                timezone.utc
            ),
            additions=1,
            files_changed=1,
            message="feat: mixed timezone",
            diff_content="--- a/src/main.py\n+++ b/src/main.py\n+print(1)",
        )
        session.add(commit)
        session.flush()

        result = batch_match_and_mark_ai_lines(
            session,
            [(commit, commit.diff_content)],
            days_window=30,
        )

        assert result == {commit.id: 1}
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_escape_like_pattern_escapes_percent_and_underscore() -> None:
    """验证 LIKE 模式转义：% 和 _ 被转为字面量。"""
    assert Normalizer.escape_like_pattern("test_utils.py") == "test\\_utils.py"
    assert Normalizer.escape_like_pattern("100%_covered.py") == "100\\%\\_covered.py"


def test_batch_query_ai_lines_like_underscore_not_wildcard() -> None:
    """验证文件名的下划线不会在 LIKE 中被当作单字符通配符匹配不同文件。"""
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

        target_record = AICodeRecord(
            event_id="evt-underscore-target",
            ai_tool="claude",
            timestamp=datetime.utcnow(),
            repo_id=repo.id,
            user_id=user.id,
            file_path="src/test_utils.py",
            diff_content="+print(1)",
            lines_added_total=1,
            status="pending",
        )
        lookalike_record = AICodeRecord(
            event_id="evt-underscore-lookalike",
            ai_tool="claude",
            timestamp=datetime.utcnow(),
            repo_id=repo.id,
            user_id=user.id,
            file_path="src/testXutils.py",
            diff_content="+print(2)",
            lines_added_total=1,
            status="pending",
        )
        session.add_all([target_record, lookalike_record])
        session.flush()

        session.add_all(
            [
                AICodeLine(
                    record_id=target_record.id,
                    line_number=1,
                    line_content="print(1)",
                    line_content_normalized="print(1)",
                ),
                AICodeLine(
                    record_id=lookalike_record.id,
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
            file_paths={"src/test_utils.py"},
            window_start=datetime(2000, 1, 1),
            window_end=datetime.utcnow(),
        )

        assert len(ai_lines) == 1
        assert ai_lines[0].record.event_id == "evt-underscore-target"
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_match_commit_lines_with_ai_fuzzy_matches_minor_whitespace_diff() -> None:
    """验证模糊匹配可容忍微小差异：commit 行多一个尾随空格。"""
    commit = SimpleNamespace(commit_url="fuzzy-one")
    commit_diff = "@@ -1,0 +1,1\n+x = foo(1, 2)"
    ai_lines = [
        AICodeLine(
            id=10,
            record_id=1,
            line_number=1,
            line_content="x = foo(1, 2) ",
            line_content_normalized="x = foo(1, 2)",
        )
    ]
    assert _match_commit_lines_with_ai(commit, commit_diff, ai_lines).matched_ai_line_ids == {10}


def test_match_commit_lines_with_ai_short_line_falls_back_to_exact_only() -> None:
    """验证短行（< 15 字符）不触发模糊匹配，只走精确路径。"""
    commit = SimpleNamespace(commit_url="short-line")
    commit_diff = "@@ -1,0 +1,1\n+pass"
    ai_lines = [
        AICodeLine(
            id=20,
            record_id=1,
            line_number=1,
            line_content="passs",
            line_content_normalized="passs",
        )
    ]
    assert _match_commit_lines_with_ai(commit, commit_diff, ai_lines).matched_ai_line_ids == set()


def test_match_commit_lines_with_ai_fuzzy_below_threshold_not_matched() -> None:
    """验证相似度低于阈值时不触发模糊匹配。"""
    commit = SimpleNamespace(commit_url="low-sim")
    commit_diff = "@@ -1,0 +1,1\n+print('hello world')"
    ai_lines = [
        AICodeLine(
            id=30,
            record_id=1,
            line_number=1,
            line_content="return calculate_total(items, discount=0.1)",
            line_content_normalized="return calculate_total(items, discount=0.1)",
        )
    ]
    assert _match_commit_lines_with_ai(commit, commit_diff, ai_lines).matched_ai_line_ids == set()


# --- File-level diff parsing tests ---


def test_extract_added_lines_by_file_groups_by_file() -> None:
    """验证文件级解析按文件分组，每个文件 position 从 1 开始递增。"""
    diff_text = "\n".join(
        [
            "--- a/main.py",
            "+++ b/main.py",
            "@@ -1,1 +1,3 @@",
            "+def foo():",
            "+    return 1",
            "--- a/utils.py",
            "+++ b/utils.py",
            "@@ -1,0 +1,1 @@",
            "+x = 1",
        ]
    )
    result = _extract_added_lines_by_file(diff_text)
    assert len(result) == 2

    main_file = [f for f in result if f.file_path == "main.py"][0]
    utils_file = [f for f in result if f.file_path == "utils.py"][0]

    assert len(main_file.lines) == 2
    assert main_file.lines[0].position == 1
    assert main_file.lines[0].content == "def foo():"
    assert main_file.lines[1].position == 2
    assert main_file.lines[1].content == "    return 1"

    assert len(utils_file.lines) == 1
    assert utils_file.lines[0].position == 1
    assert utils_file.lines[0].content == "x = 1"


def test_extract_added_lines_by_file_skips_metadata_and_blanks() -> None:
    """验证跳过 /dev/null 元信息、@@ 行、空行、纯空白行。"""
    diff_text = "\n".join(
        [
            "--- /dev/null",
            "+++ b/new.py",
            "@@ -0,0 +1,4 @@",
            "+print('hi')",
            "+",
            "+    ",
            "+y = 2",
        ]
    )
    result = _extract_added_lines_by_file(diff_text)
    assert len(result) == 1
    assert len(result[0].lines) == 2
    contents = [line.content for line in result[0].lines]
    assert contents == ["print('hi')", "y = 2"]


def test_extract_added_lines_by_file_uses_unknown_for_missing_path() -> None:
    """验证当 diff 没有文件路径时使用 'unknown'。"""
    diff_text = "@@ -1,0 +1,1 @@\n+hello"
    result = _extract_added_lines_by_file(diff_text)
    assert len(result) == 1
    assert result[0].file_path == "unknown"
    assert result[0].lines[0].content == "hello"


# --- File-level diff persistence tests ---


def test_batch_match_persists_file_diffs() -> None:
    """验证匹配后 CommitFileDiff 记录被正确持久化。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        from app.core.models import CommitFileDiff

        user = User(git_name="alice", worker_id="001508")
        repo = Repo(
            repo_key="group/repo-diff",
            name="group/repo-diff",
            web_url="https://example.com/group/repo-diff",
        )
        session.add_all([user, repo])
        session.flush()

        ai_record = AICodeRecord(
            event_id="evt-file-diff",
            ai_tool="claude",
            timestamp=datetime(2026, 5, 10, 10, 0, 0),
            repo_id=repo.id,
            user_id=user.id,
            file_path="src/main.py",
            diff_content="+def foo():",
            lines_added_total=1,
            status="pending",
        )
        session.add(ai_record)
        session.flush()
        session.add(
            AICodeLine(
                record_id=ai_record.id,
                line_number=1,
                line_content="def foo():",
                line_content_normalized="def foo():",
            )
        )

        commit = CommitStat(
            repo_id=repo.id,
            user_id=user.id,
            commit_url="https://example.com/group/repo-diff/-/commit/persist1",
            patch_fingerprint="fp-persist-file-diff",
            committed_at=datetime(2026, 5, 10, 11, 0, 0),
            additions=2,
            files_changed=2,
            message="feat: persist test",
            diff_content="--- a/src/main.py\n+++ b/src/main.py\n@@ -1,0 +1,2 @@\n+def foo():\n+    return 1\n--- a/src/utils.py\n+++ b/src/utils.py\n@@ -1,0 +1,1 @@\n+x = 1",
        )
        session.add(commit)
        session.flush()

        result = batch_match_and_mark_ai_lines(
            session,
            [(commit, commit.diff_content)],
            days_window=30,
        )
        assert result == {commit.id: 1}

        session.flush()
        diffs = session.query(CommitFileDiff).filter(
            CommitFileDiff.commit_id == commit.id
        ).order_by(CommitFileDiff.file_path).all()
        assert len(diffs) == 2

        main_diff = diffs[0]
        assert main_diff.file_path == "src/main.py"
        assert main_diff.added_line_count == 2
        assert main_diff.ai_line_count == 1
        added = json.loads(main_diff.added_lines_json)
        assert len(added) == 2
        ai_positions = json.loads(main_diff.ai_line_positions_json)
        assert ai_positions == [1]

        utils_diff = diffs[1]
        assert utils_diff.file_path == "src/utils.py"
        assert utils_diff.added_line_count == 1
        assert utils_diff.ai_line_count == 0
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_batch_match_saves_file_diffs_even_without_ai_match() -> None:
    """验证即使没有任何 AI 命中，仍然保存文件级新增行明细。"""
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        from app.core.models import CommitFileDiff

        user = User(git_name="alice", worker_id="001508")
        repo = Repo(
            repo_key="group/repo-noai",
            name="group/repo-noai",
            web_url="https://example.com/group/repo-noai",
        )
        session.add_all([user, repo])
        session.flush()

        commit = CommitStat(
            repo_id=repo.id,
            user_id=user.id,
            commit_url="https://example.com/group/repo-noai/-/commit/noaimatch",
            patch_fingerprint="fp-no-ai",
            committed_at=datetime(2026, 5, 10, 11, 0, 0),
            additions=1,
            files_changed=1,
            message="no ai match",
            diff_content="--- a/src/main.py\n+++ b/src/main.py\n@@ -1,0 +1,1 @@\n+x = 42",
        )
        session.add(commit)
        session.flush()

        result = batch_match_and_mark_ai_lines(
            session,
            [(commit, commit.diff_content)],
            days_window=30,
        )
        assert result == {commit.id: 0}

        session.flush()
        diffs = session.query(CommitFileDiff).filter(
            CommitFileDiff.commit_id == commit.id
        ).all()
        assert len(diffs) == 1
        assert diffs[0].ai_line_count == 0
        assert diffs[0].added_line_count == 1
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
