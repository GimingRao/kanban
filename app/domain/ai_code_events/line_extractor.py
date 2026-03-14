from __future__ import annotations


def extract_added_lines(added_content: str) -> list[str]:
    """提取 AI 代码事件中的非空新增代码行。"""
    added_lines: list[str] = []
    for line in added_content.splitlines():
        if not line or line.isspace():
            continue
        added_lines.append(line)
    return added_lines
