from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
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

if TYPE_CHECKING:
    pass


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


class MCPService(Base):
    """Model for MCP (Model Context Protocol) services.

    This table stores configuration for MCP services that can be used
    to extend AI assistant capabilities with external tools and resources.
    """

    __tablename__ = "mcp_services"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), unique=True, nullable=False)
    description = Column(String(1000), nullable=True)
    service_type = Column(String(50), nullable=False)  # 'stdio', 'sse', 'websocket'
    command = Column(String(500), nullable=True)  # Command for stdio services
    args = Column(Text, nullable=True)  # Arguments for the command (stored as JSON string)
    url = Column(String(500), nullable=True)  # URL for SSE/WebSocket services
    enabled = Column(Boolean, default=True, nullable=False)
    timeout = Column(Integer, default=30, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    configs = relationship("MCPConfig", back_populates="service", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("name", name="uq_mcp_services_name"),
        Index("ix_mcp_services_name", "name"),
        Index("ix_mcp_services_enabled", "enabled"),
        Index("ix_mcp_services_type", "service_type"),
    )


class MCPConfig(Base):
    """Model for MCP service configuration entries.

    This table stores key-value configuration pairs for MCP services,
    allowing flexible configuration of service parameters.
    """

    __tablename__ = "mcp_configs"

    id = Column(Integer, primary_key=True)
    service_id = Column(Integer, ForeignKey("mcp_services.id"), nullable=False)
    key = Column(String(255), nullable=False)
    value = Column(Text, nullable=False)
    value_type = Column(String(20), default="string", nullable=False)  # 'string', 'int', 'bool', 'json'
    description = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    service = relationship("MCPService", back_populates="configs")

    __table_args__ = (
        UniqueConstraint("service_id", "key", name="uq_mcp_configs_service_key"),
        Index("ix_mcp_configs_service_id", "service_id"),
        Index("ix_mcp_configs_key", "key"),
    )


class Skill(Base):
    """Model for representing a skill or technology.

    Skills represent technical capabilities, programming languages,
    frameworks, tools, or other competencies that users may have.
    """

    __tablename__ = "skills"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    category = Column(String(100), nullable=True)
    icon = Column(String(100), nullable=True)
    color = Column(String(20), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    display_order = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    # Relationships
    user_skills = relationship("UserSkill", back_populates="skill", cascade="all, delete-orphan")
    mcp_skills = relationship("McpSkill", back_populates="skill", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_skills_slug", "slug", unique=True),
        Index("ix_skills_category", "category"),
        Index("ix_skills_is_active", "is_active"),
    )


class Mcp(Base):
    """Model for representing an MCP (Model Context Protocol) catalog entry.

    Mcp represents a tool/server available in the MCP catalog that can be
    used with AI assistants to provide additional capabilities.
    """

    __tablename__ = "mcps"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    version = Column(String(50), nullable=True)
    author = Column(String(255), nullable=True)
    repository_url = Column(String(512), nullable=True)
    homepage_url = Column(String(512), nullable=True)
    license = Column(String(100), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    display_order = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    # Relationships
    mcp_skills = relationship("McpSkill", back_populates="mcp", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_mcps_slug", "slug", unique=True),
        Index("ix_mcps_is_active", "is_active"),
    )


class UserSkill(Base):
    """Junction model for user-skill relationships.

    Represents a user's proficiency with a particular skill,
    including proficiency level, years of experience, and last used date.
    """

    __tablename__ = "user_skills"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    skill_id = Column(Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False)
    proficiency_level = Column(Integer, default=1, nullable=False)  # 1-5 scale
    years_of_experience = Column(Integer, default=0, nullable=False)
    last_used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    # Relationships
    user = relationship("User", backref="user_skills")
    skill = relationship("Skill", back_populates="user_skills")

    __table_args__ = (
        UniqueConstraint("user_id", "skill_id", name="uq_user_skills_user_skill"),
        Index("ix_user_skills_user_id", "user_id"),
        Index("ix_user_skills_skill_id", "skill_id"),
    )


class McpSkill(Base):
    """Junction model for MCP-skill relationships.

    Represents the skills that are associated with or required
    for using a particular MCP tool/server from the catalog.
    """

    __tablename__ = "mcp_skills"

    id = Column(Integer, primary_key=True)
    mcp_id = Column(Integer, ForeignKey("mcps.id", ondelete="CASCADE"), nullable=False)
    skill_id = Column(Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Relationships
    mcp = relationship("Mcp", back_populates="mcp_skills")
    skill = relationship("Skill", back_populates="mcp_skills")

    __table_args__ = (
        UniqueConstraint("mcp_id", "skill_id", name="uq_mcp_skills_mcp_skill"),
        Index("ix_mcp_skills_mcp_id", "mcp_id"),
        Index("ix_mcp_skills_skill_id", "skill_id"),
    )
