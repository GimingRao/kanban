from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .db import Base


class Repo(Base):
    __tablename__ = "repos"

    id = Column(Integer, primary_key=True)
    repo_key = Column(String(255), unique=True, nullable=False)
    name = Column(String(255), nullable=False)
    web_url = Column(String(512))
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    commit_stats = relationship("CommitStat", back_populates="repo")
    daily_stats = relationship("DailyStat", back_populates="repo")
    job_states = relationship("JobState", back_populates="repo")
    ai_code_records = relationship("AICodeRecord", back_populates="repo")


class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    parent_id = Column(Integer, ForeignKey("departments.id"))
    path = Column(String(512), nullable=False)

    parent = relationship("Department", remote_side=[id], back_populates="children")
    children = relationship("Department", back_populates="parent")
    users = relationship("User", back_populates="department")

    __table_args__ = (
        Index("ix_departments_path", "path"),
        Index("ix_departments_parent_id", "parent_id"),
    )


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    gitlab_user_id = Column(BigInteger, nullable=False, unique=True)
    username = Column(String(255), nullable=False)
    name = Column(String(255))
    email = Column(String(255))
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    worker_id = Column(String(255), unique=True, nullable=True)

    commit_stats = relationship("CommitStat", back_populates="user")
    daily_stats = relationship("DailyStat", back_populates="user")
    department = relationship("Department", back_populates="users")
    ai_code_records = relationship("AICodeRecord", back_populates="user")

    __table_args__ = (
        Index("ix_users_gitlab_id", "gitlab_user_id"),
        Index("ix_users_department_id", "department_id"),
    )


class CommitStat(Base):
    __tablename__ = "commit_stats"

    id = Column(Integer, primary_key=True)
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    commit_sha = Column(String(64), nullable=False, unique=True)
    patch_fingerprint = Column(String(64), nullable=False)
    committed_at = Column(DateTime, nullable=False)
    additions = Column(Integer, nullable=False, default=0)
    files_changed = Column(Integer, nullable=False, default=0)
    message = Column(Text)
    ai_generated_lines = Column(Integer, nullable=False, default=0)

    repo = relationship("Repo", back_populates="commit_stats")
    user = relationship("User", back_populates="commit_stats")

    __table_args__ = (
        UniqueConstraint(
            "repo_id",
            "patch_fingerprint",
            name="uq_commit_stats_repo_patch_fingerprint",
        ),
        Index("ix_commit_stats_repo_user_time", "repo_id", "user_id", "committed_at"),
    )


class DailyStat(Base):
    __tablename__ = "daily_stats"

    id = Column(Integer, primary_key=True)
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    day = Column(Date, nullable=False)
    added = Column(Integer, nullable=False, default=0)
    commits_count = Column(Integer, nullable=False, default=0)

    repo = relationship("Repo", back_populates="daily_stats")
    user = relationship("User", back_populates="daily_stats")

    __table_args__ = (
        UniqueConstraint("repo_id", "user_id", "day", name="uq_daily_repo_user_day"),
        Index("ix_daily_stats_repo_user_day", "repo_id", "user_id", "day"),
    )


class JobState(Base):
    __tablename__ = "job_state"

    id = Column(Integer, primary_key=True)
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=False)
    branch = Column(String(255), nullable=False)
    last_commit_sha = Column(String(64))
    last_commit_time = Column(DateTime)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    repo = relationship("Repo", back_populates="job_states")

    __table_args__ = (
        UniqueConstraint("repo_id", "branch", name="uq_job_state_repo_branch"),
        Index("ix_job_state_repo_branch", "repo_id", "branch"),
    )


class AICodeRecord(Base):
    """Model for tracking AI-generated code events.

    This table records events from AI tools (Claude Code, Cursor) that generate
    code changes. These events are later matched with actual commits to update
    commit statistics with AI-generated line counts.
    """

    __tablename__ = "ai_code_records"

    id = Column(Integer, primary_key=True)
    event_id = Column(String(64), unique=True, nullable=False)
    worker_id = Column(String(255), nullable=False)
    ai_tool = Column(String(50), nullable=False)  # 'claude-code', 'cursor'
    timestamp = Column(DateTime, nullable=False)

    # Relationship information
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    file_path = Column(String(512), nullable=False)

    # Diff information
    diff_content = Column(Text, nullable=False)
    lines_added_total = Column(Integer, default=0)

    # Status: pending, partially_matched, fully_matched
    status = Column(String(20), default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    repo = relationship("Repo", back_populates="ai_code_records")
    user = relationship("User", back_populates="ai_code_records")
    lines = relationship("AICodeLine", back_populates="record", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("event_id", name="uq_ai_code_records_event_id"),
        Index("ix_ai_code_records_event_id", "event_id", unique=True),
        Index("ix_ai_code_records_worker_id", "worker_id"),
        Index("ix_ai_code_records_timestamp", "timestamp"),
        Index("ix_ai_code_records_repo_id", "repo_id"),
        Index("ix_ai_code_records_user_id", "user_id"),
    )


class AICodeLine(Base):
    """Model for storing individual code lines from AI-generated diffs.

    This table stores each added line from an AI-generated diff, enabling
    precise matching with actual commits. The normalized content allows
    for fuzzy matching (ignoring whitespace differences).
    """

    __tablename__ = "ai_code_lines"

    id = Column(Integer, primary_key=True)
    record_id = Column(Integer, ForeignKey("ai_code_records.id"), nullable=False)
    line_number = Column(Integer, nullable=False)
    line_content = Column(Text, nullable=False)  # Original content
    line_content_normalized = Column(Text, nullable=False)  # Normalized for matching

    # Relationships
    record = relationship("AICodeRecord", back_populates="lines")

    __table_args__ = (
        Index("ix_ai_code_lines_record_line", "record_id", "line_number"),
        Index("ix_ai_code_lines_normalized", "line_content_normalized"),
    )
