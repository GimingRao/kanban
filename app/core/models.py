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

    commit_stats = relationship("CommitStat", back_populates="user")
    daily_stats = relationship("DailyStat", back_populates="user")
    department = relationship("Department", back_populates="users")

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
