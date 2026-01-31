"""Code Matcher for AI Code Events and Commits."""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from app.core.models import AICodeLine, AICodeRecord, CommitStat, Repo, User
from app.domain.ai_code_consumer.parser import ParsedMessage

logger = logging.getLogger(__name__)


class CodeMatcher:
    """Matcher for AI-generated code events and actual commits.

    This class handles the logic of matching AI code records with commits
    based on file path, timing, and diff content similarity.
    """

    def __init__(self) -> None:
        """Initialize the code matcher."""
        self._matches_found = 0
        self._matches_attempted = 0

    def find_repo_by_name(
        self,
        session: Session,
        repo_name: str,
    ) -> Repo | None:
        """Find a repository by its name.

        The repo_name is expected to be in format "group/project".
        This method tries to match against both the repo_key and name fields.

        Args:
            session: Database session
            repo_name: Repository name in format "group/project"

        Returns:
            Repo | None: Matching repository or None if not found
        """
        if not repo_name:
            return None

        from sqlalchemy import select

        # Try exact match with repo_key first
        stmt = select(Repo).where(Repo.repo_key == repo_name)
        repo = session.execute(stmt).scalars().first()

        if repo:
            logger.debug(f"Found repo by repo_key: {repo_name} -> {repo.id}")
            return repo

        # Try exact match with name
        stmt = select(Repo).where(Repo.name == repo_name)
        repo = session.execute(stmt).scalars().first()

        if repo:
            logger.debug(f"Found repo by name: {repo_name} -> {repo.id}")
            return repo

        # Try case-insensitive match
        stmt = select(Repo).where(Repo.name.ilike(repo_name))
        repo = session.execute(stmt).scalars().first()

        if repo:
            logger.debug(f"Found repo by case-insensitive name: {repo_name} -> {repo.id}")
            return repo

        logger.warning(f"Repository not found: {repo_name}")
        return None

    def find_user_by_worker_id(
        self,
        session: Session,
        worker_id: str,
    ) -> User | None:
        """Find a user by their worker_id.

        Args:
            session: Database session
            worker_id: Worker/user identifier from AI tool

        Returns:
            User | None: Matching user or None if not found
        """
        if not worker_id or worker_id == "unknown":
            return None

        from sqlalchemy import select

        # Try exact match
        stmt = select(User).where(User.worker_id == worker_id)
        user = session.execute(stmt).scalars().first()

        if user:
            logger.debug(f"Found user by worker_id: {worker_id} -> {user.id}")
            return user

        logger.warning(f"User not found for worker_id: {worker_id}")
        return None

    def find_matching_commit(
        self,
        session: Session,
        record: AICodeRecord,
        time_window_minutes: int = 60,
    ) -> CommitStat | None:
        """Find a matching commit for an AI code record.

        Args:
            session: Database session
            record: AI code record to match
            time_window_minutes: Time window in minutes to search for commits

        Returns:
            CommitStat | None: Matching commit or None if not found
        """
        self._matches_attempted += 1

        # Query commits within time window and for the same file/repo
        # TODO: Implement actual matching logic
        # This is a placeholder for the matching algorithm

        logger.debug(
            f"Searching for commit match for record {record.event_id} "
            f"(worker: {record.worker_id}, file: {record.file_path})"
        )

        return None

    def calculate_diff_similarity(
        self,
        ai_diff: str,
        commit_diff: str,
    ) -> float:
        """Calculate similarity between two diffs.

        Args:
            ai_diff: AI-generated diff
            commit_diff: Commit diff

        Returns:
            float: Similarity score between 0 and 1
        """
        # TODO: Implement diff similarity calculation
        # This could use:
        # - Line-by-line comparison
        # - Levenshtein distance
        # - Token-based comparison
        return 0.0

    def extract_added_lines(self, diff_content: str) -> list[str]:
        """Extract added lines from a unified diff.

        Extracts all lines starting with '+' (indicating additions),
        excluding:
        - Diff header lines (+++, ---, @@)
        - Empty lines (only whitespace)

        Args:
            diff_content: Unified diff content

        Returns:
            list[str]: List of added line contents (without the '+' prefix)
        """
        added_lines: list[str] = []

        for line in diff_content.splitlines():
            # Only process lines starting with '+'
            if not line.startswith("+"):
                continue

            # Skip diff header lines
            if line.startswith("+++"):
                continue
            if line.startswith("---"):
                continue
            if line.startswith("@@"):
                continue

            # Extract content (remove '+' prefix)
            content = line[1:]

            # Skip empty lines
            if not content or content.isspace():
                continue

            added_lines.append(content)

        return added_lines

    def normalize_diff_line(self, line: str) -> str:
        """Normalize a diff line for comparison.

        Removes whitespace differences and normalizes common patterns.

        Args:
            line: Diff line to normalize

        Returns:
            str: Normalized line
        """
        # Remove leading +/-
        if line.startswith(("+", "-", " ")):
            content = line[1:]
        else:
            content = line

        # Collapse all whitespace
        content = re.sub(r"\s+", "", content)

        return content.strip()

    def get_stats(self) -> dict[str, int]:
        """Get matcher statistics.

        Returns:
            dict: Statistics dictionary
        """
        return {
            "matches_attempted": self._matches_attempted,
            "matches_found": self._matches_found,
        }

    def reset_stats(self) -> None:
        """Reset matcher statistics."""
        self._matches_attempted = 0
        self._matches_found = 0
