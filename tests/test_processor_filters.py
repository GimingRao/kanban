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


def test_filter_lines_filters_c_style_multiline_comment_block() -> None:
    lines = [
        "/* block start",
        "still comment",
        "block end */",
        "const a = 1;",
    ]
    result = filter_lines(".js", lines)
    assert result == ["const a = 1;"]


def test_filter_lines_keeps_code_outside_inline_c_style_block_comment() -> None:
    lines = ["const a = 1; /* comment */", "/* prefix */ const b = 2;"]
    result = filter_lines(".js", lines)
    assert result == ["const a = 1; ", " const b = 2;"]


def test_filter_lines_filters_python_triple_quote_block() -> None:
    lines = [
        '"""doc start',
        "still doc",
        'doc end"""',
        "def f():",
        "    return 1",
    ]
    result = filter_lines(".py", lines)
    assert result == ["def f():", "    return 1"]
