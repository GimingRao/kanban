"""AI Code Matching Domain Module.

This module provides functionality for matching AI-generated code records
with actual commits based on line-level content matching.
"""

from __future__ import annotations

from .matcher import (
    _extract_added_lines_from_diff,
    _group_commits_by_user_repo,
    _normalize_line,
    _update_record_status,
    batch_match_and_mark_ai_lines,
)

__all__ = [
    "_extract_added_lines_from_diff",
    "_group_commits_by_user_repo",
    "_normalize_line",
    "_update_record_status",
    "batch_match_and_mark_ai_lines",
]
