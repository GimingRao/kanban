"""Matching helpers for AI code consumer."""

from __future__ import annotations

import logging
import re

from sqlalchemy.orm import Session

from app.core.models import AICodeRecord, CommitStat, Repo, User

logger = logging.getLogger(__name__)


class CodeMatcher:
    """Helper methods for repository/user lookup and text extraction."""

    def __init__(self) -> None:
        self._matches_found = 0
        self._matches_attempted = 0

    def find_repo_by_name(
        self,
        session: Session,
        repo_name: str,
    ) -> Repo | None:
        if not repo_name:
            return None

        from sqlalchemy import select

        stmt = select(Repo).where(Repo.repo_key == repo_name)
        repo = session.execute(stmt).scalars().first()
        if repo:
            logger.debug("Found repo by repo_key: %s -> %s", repo_name, repo.id)
            return repo

        stmt = select(Repo).where(Repo.name == repo_name)
        repo = session.execute(stmt).scalars().first()
        if repo:
            logger.debug("Found repo by name: %s -> %s", repo_name, repo.id)
            return repo

        stmt = select(Repo).where(Repo.name.ilike(repo_name))
        repo = session.execute(stmt).scalars().first()
        if repo:
            logger.debug("Found repo by case-insensitive name: %s -> %s", repo_name, repo.id)
            return repo

        logger.warning("Repository not found: %s", repo_name)
        return None

    def find_user_by_email(
        self,
        session: Session,
        email: str | None,
    ) -> User | None:
        normalized_email = (email or "").strip().lower()
        if not normalized_email:
            return None

        from sqlalchemy import func, select

        stmt = select(User).where(func.lower(User.email) == normalized_email)
        user = session.execute(stmt).scalars().first()
        if user:
            logger.debug("Found user by email: %s -> %s", normalized_email, user.id)
            return user

        logger.warning("User not found for email: %s", normalized_email)
        return None

    def find_user_by_worker_id(
        self,
        session: Session,
        worker_id: str,
    ) -> User | None:
        if not worker_id or worker_id == "unknown":
            return None

        from sqlalchemy import select

        stmt = select(User).where(User.worker_id == worker_id)
        user = session.execute(stmt).scalars().first()
        if user:
            logger.debug("Found user by worker_id: %s -> %s", worker_id, user.id)
            return user

        logger.warning("User not found for worker_id: %s", worker_id)
        return None

    def find_user(
        self,
        session: Session,
        user_email: str | None,
        worker_id: str,
    ) -> User | None:
        user = self.find_user_by_email(session, user_email)
        if user:
            return user
        return self.find_user_by_worker_id(session, worker_id)

    def find_matching_commit(
        self,
        session: Session,
        record: AICodeRecord,
        time_window_minutes: int = 60,
    ) -> CommitStat | None:
        self._matches_attempted += 1
        logger.debug(
            "Searching for commit match for record %s (worker: %s, file: %s, window: %s mins)",
            record.event_id,
            record.worker_id,
            record.file_path,
            time_window_minutes,
        )
        return None

    def calculate_diff_similarity(
        self,
        ai_diff: str,
        commit_diff: str,
    ) -> float:
        _ = (ai_diff, commit_diff)
        return 0.0

    def extract_added_lines(self, added_content: str) -> list[str]:
        """Extract non-empty lines from plain `changes.added_content` text."""
        added_lines: list[str] = []
        for line in added_content.splitlines():
            if not line or line.isspace():
                continue
            added_lines.append(line)
        return added_lines

    def normalize_diff_line(self, line: str) -> str:
        if line.startswith(("+", "-", " ")):
            content = line[1:]
        else:
            content = line
        content = re.sub(r"\s+", "", content)
        return content.strip()

    def get_stats(self) -> dict[str, int]:
        return {
            "matches_attempted": self._matches_attempted,
            "matches_found": self._matches_found,
        }

    def reset_stats(self) -> None:
        self._matches_attempted = 0
        self._matches_found = 0
