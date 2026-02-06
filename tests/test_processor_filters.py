from __future__ import annotations

from app.domain.processor.filters import filter_lines


def test_filter_lines_filters_empty_whitespace_and_python_comments() -> None:
    lines = ["", "   ", "# c1", "  # c2", "print('x')", " value = 1"]
    result = filter_lines(".py", lines)
    assert result == ["print('x')", " value = 1"]


def test_filter_lines_uses_extension_specific_comment_syntax() -> None:
    lines = ["// js comment", " const a = 1;", "# hash-comment-kept-in-js"]
    result = filter_lines(".js", lines)
    assert result == [" const a = 1;", "# hash-comment-kept-in-js"]
