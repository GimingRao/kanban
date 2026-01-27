from app.domain.processor.filters import filter_lines


def test_filter_lines_removes_empty_and_comment_lines():
    lines = ["", "   ", "# comment", "code()", "  # indented comment", "value"]
    result = filter_lines(".py", lines)
    assert result == ["code()", "value"]
