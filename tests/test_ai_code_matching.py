from __future__ import annotations

from types import SimpleNamespace

from app.core.models import AICodeLine
from app.domain.ai_code_matching.matcher import (
    _extract_added_lines_from_diff,
    _file_path_matches,
    _match_commit_lines_with_ai,
)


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
    assert _file_path_matches(
        "apps/backend/src/main.py", "src/main.py"
    )


def test_file_path_matches_rejects_non_suffix_match() -> None:
    assert not _file_path_matches(
        "apps/backend/src/main.py", "other/main.py"
    )
