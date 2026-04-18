"""Leaderboard qualification rules reused from BI service."""

from __future__ import annotations

from app.domain.leaderboard.constants import (
    DEPARTMENT_LEVEL2_MIN_COMMITS,
    DEPARTMENT_LEVEL2_MIN_TOTAL_LINES,
    DEPARTMENT_LEVEL3_MIN_COMMITS,
    DEPARTMENT_LEVEL3_MIN_TOTAL_LINES,
    PERSONAL_MIN_COMMITS,
    PERSONAL_MIN_TOTAL_LINES,
)


def get_user_rules() -> dict[str, int]:
    """Return personal threshold rules."""
    return {
        "min_total_lines": PERSONAL_MIN_TOTAL_LINES,
        "min_commits": PERSONAL_MIN_COMMITS,
    }


def get_department_rules(level: int | None) -> dict[str, int]:
    """Return department threshold rules for the requested level."""
    if level == 2:
        return {
            "min_total_lines": DEPARTMENT_LEVEL2_MIN_TOTAL_LINES,
            "min_commits": DEPARTMENT_LEVEL2_MIN_COMMITS,
        }
    if level == 3:
        return {
            "min_total_lines": DEPARTMENT_LEVEL3_MIN_TOTAL_LINES,
            "min_commits": DEPARTMENT_LEVEL3_MIN_COMMITS,
        }
    # Default to level2 when no level specified, matching BI behavior.
    return {
        "min_total_lines": DEPARTMENT_LEVEL2_MIN_TOTAL_LINES,
        "min_commits": DEPARTMENT_LEVEL2_MIN_COMMITS,
    }


def is_user_qualified(total_lines: int, commits_count: int) -> bool:
    """Check if a user meets personal qualification thresholds."""
    return total_lines >= PERSONAL_MIN_TOTAL_LINES and commits_count >= PERSONAL_MIN_COMMITS


def is_department_qualified(total_lines: int, commits_count: int, level: int | None) -> bool:
    """Check if a department meets qualification thresholds for the given level."""
    rules = get_department_rules(level)
    return total_lines >= rules["min_total_lines"] and commits_count >= rules["min_commits"]
