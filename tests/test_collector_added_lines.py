from __future__ import annotations

from app.domain.collector.service import _count_added_lines, _extract_added_lines


def test_extract_added_lines_ignores_diff_metadata() -> None:
    diff_text = "\n".join(
        [
            "--- a/app.py",
            "+++ b/app.py",
            "@@ -1,2 +1,3 @@",
            "+print('ok')",
            "+    value = 1",
            "-print('old')",
        ]
    )
    assert _extract_added_lines(".py", diff_text) == ["print('ok')", "    value = 1"]


def test_count_added_lines_cancels_whitespace_equivalent_replacement() -> None:
    diff_text = "@@ -1,1 +1,1\n-aaa\n+   aaa"
    assert _count_added_lines(".py", diff_text) == 0


def test_count_added_lines_counts_real_content_change() -> None:
    diff_text = "@@ -1,1 +1,1\n-aaa\n+aab"
    assert _count_added_lines(".py", diff_text) == 1


def test_count_added_lines_uses_multiset_cancellation_for_duplicates() -> None:
    diff_text = "@@ -1,2 +1,3\n+foo\n+foo\n-foo"
    assert _count_added_lines(".py", diff_text) == 1
