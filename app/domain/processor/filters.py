from __future__ import annotations

import re
from typing import Iterable

EXCLUDED_EXTENSIONS = {".md", ".markdown", ".json", ".yml", ".yaml"}

COMMENT_REGEX_BY_EXT = {
    ".py": re.compile(r"^\s*#"),
    ".sh": re.compile(r"^\s*#"),
    ".rb": re.compile(r"^\s*#"),
    ".go": re.compile(r"^\s*//"),
    ".js": re.compile(r"^\s*//"),
    ".ts": re.compile(r"^\s*//"),
    ".java": re.compile(r"^\s*//"),
    ".c": re.compile(r"^\s*//"),
    ".cc": re.compile(r"^\s*//"),
    ".cpp": re.compile(r"^\s*//"),
    ".cs": re.compile(r"^\s*//"),
}

DEFAULT_COMMENT_REGEX = re.compile(r"^\s*#")

C_STYLE_BLOCK_COMMENT_EXTENSIONS = {
    ".go",
    ".js",
    ".ts",
    ".java",
    ".c",
    ".cc",
    ".cpp",
    ".cs",
}

PYTHON_BLOCK_COMMENT_EXTENSIONS = {".py"}


def _strip_c_style_block_comments(
    line: str,
    in_block: bool,
) -> tuple[str, bool]:
    text = line
    block_open = in_block
    while True:
        if block_open:
            end_idx = text.find("*/")
            if end_idx < 0:
                return "", True
            text = text[end_idx + 2 :]
            block_open = False

        start_idx = text.find("/*")
        if start_idx < 0:
            return text, False

        end_idx = text.find("*/", start_idx + 2)
        if end_idx < 0:
            return text[:start_idx], True

        text = text[:start_idx] + text[end_idx + 2 :]


def _consume_python_triple_quote_block(
    line: str,
    active_token: str | None,
) -> tuple[str, str | None]:
    stripped = line.lstrip()

    if active_token is not None:
        end_idx = line.find(active_token)
        if end_idx < 0:
            return "", active_token
        return line[end_idx + len(active_token) :], None

    if stripped.startswith('"""'):
        token = '"""'
    elif stripped.startswith("'''"):
        token = "'''"
    else:
        return line, None

    start_idx = line.find(token)
    end_idx = line.find(token, start_idx + len(token))
    if end_idx >= 0:
        return line[end_idx + len(token) :], None
    return "", token


def is_file_excluded(ext: str | None) -> bool:
    if not ext:
        return False
    return ext.lower() in EXCLUDED_EXTENSIONS


def filter_lines(ext: str | None, lines: Iterable[str]) -> list[str]:
    if not lines:
        return []

    normalized_ext = (ext or "").lower()
    regex = COMMENT_REGEX_BY_EXT.get(normalized_ext, DEFAULT_COMMENT_REGEX)
    filtered: list[str] = []
    in_c_style_block = False
    active_py_triple_quote: str | None = None

    for line in lines:
        text = line

        if normalized_ext in C_STYLE_BLOCK_COMMENT_EXTENSIONS:
            text, in_c_style_block = _strip_c_style_block_comments(
                text, in_c_style_block
            )

        if normalized_ext in PYTHON_BLOCK_COMMENT_EXTENSIONS:
            text, active_py_triple_quote = _consume_python_triple_quote_block(
                text, active_py_triple_quote
            )

        if not text.strip():
            continue
        if regex.match(text):
            continue
        filtered.append(text)
    return filtered
