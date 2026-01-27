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

    users = relationship("User", back_populates="repo")
    commit_stats = relationship("CommitStat", back_populates="repo")
    daily_stats = relationship("DailyStat", back_populates="repo")
    job_state = relationship("JobState", back_populates="repo", uselist=False)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=False)
    gitlab_user_id = Column(BigInteger, nullable=False)
    username = Column(String(255), nullable=False)
    name = Column(String(255))
    email = Column(String(255))

    repo = relationship("Repo", back_populates="users")
    commit_stats = relationship("CommitStat", back_populates="user")
    daily_stats = relationship("DailyStat", back_populates="user")

    __table_args__ = (Index("ix_users_repo_gitlab", "repo_id", "gitlab_user_id"),)


class CommitStat(Base):
    __tablename__ = "commit_stats"

    id = Column(Integer, primary_key=True)
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    commit_sha = Column(String(64), nullable=False, unique=True)
    committed_at = Column(DateTime, nullable=False)
    additions = Column(Integer, nullable=False, default=0)
    deletions = Column(Integer, nullable=False, default=0)
    files_changed = Column(Integer, nullable=False, default=0)
    message = Column(Text)

    repo = relationship("Repo", back_populates="commit_stats")
    user = relationship("User", back_populates="commit_stats")

    __table_args__ = (
        Index("ix_commit_stats_repo_user_time", "repo_id", "user_id", "committed_at"),
    )


class DailyStat(Base):
    __tablename__ = "daily_stats"

    id = Column(Integer, primary_key=True)
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    day = Column(Date, nullable=False)
    added = Column(Integer, nullable=False, default=0)
    deleted = Column(Integer, nullable=False, default=0)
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
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=False, unique=True)
    last_commit_sha = Column(String(64))
    last_commit_time = Column(DateTime)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    repo = relationship("Repo", back_populates="job_state")
