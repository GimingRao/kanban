from __future__ import annotations

from typing import Iterable

import re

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


def is_file_excluded(ext: str | None) -> bool:
    if not ext:
        return False
    return ext.lower() in EXCLUDED_EXTENSIONS


def filter_lines(ext: str | None, lines: Iterable[str]) -> list[str]:
    if not lines:
        return []

    regex = COMMENT_REGEX_BY_EXT.get((ext or "").lower(), DEFAULT_COMMENT_REGEX)
    filtered: list[str] = []
    for line in lines:
        if not line.strip():
            continue
        if regex.match(line):
            continue
        filtered.append(line)
    return filtered
