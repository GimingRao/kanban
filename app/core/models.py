from __future__ import annotations

import json
from datetime import datetime

from app.utils import Normalizer

from sqlalchemy import (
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


class Repo(Base):
    """仓库实体，保存代码仓基础信息。"""

    __tablename__ = "repos"

    id = Column(Integer, primary_key=True)
    repo_key = Column(String(255), unique=True, nullable=False)
    name = Column(String(255), nullable=False)
    project_name = Column(String(255), nullable=True)
    web_url = Column(String(512))
    aliases_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    commit_stats = relationship("CommitStat", back_populates="repo")
    daily_stats = relationship("DailyStat", back_populates="repo")

    @property
    def aliases(self) -> tuple[str, ...]:
        """解析 aliases_json 并返回标准化后的仓库别名列表。"""
        if not self.aliases_json:
            return ()

        try:
            raw_aliases = json.loads(self.aliases_json)
        except (TypeError, ValueError):
            return ()

        if not isinstance(raw_aliases, list):
            return ()

        normalized_aliases: list[str] = []
        seen: set[str] = set()
        for raw_alias in raw_aliases:
            normalized_alias = Normalizer.repo_url(raw_alias)
            if not normalized_alias or normalized_alias in seen:
                continue
            normalized_aliases.append(normalized_alias)
            seen.add(normalized_alias)

        return tuple(normalized_aliases)

    @property
    def normalized_web_url(self) -> str | None:
        """返回标准化后的仓库主 URL。"""
        return Normalizer.repo_url(self.web_url)


class Department(Base):
    """部门实体。"""

    __tablename__ = "departments"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    parent_id = Column(Integer, ForeignKey("departments.id"))
    path = Column(String(512), nullable=False)

    parent = relationship("Department", remote_side=[id], back_populates="children")
    children = relationship("Department", back_populates="parent")
    users = relationship("User", back_populates="department")
    visible_to_departments = relationship("SkillVisibleDepartment", back_populates="department", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_departments_path", "path"),
        Index("ix_departments_parent_id", "parent_id"),
    )


class User(Base):
    """用户实体。"""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    git_name = Column(String(255), nullable=True)
    name = Column(String(255))
    email = Column(String(255))
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    worker_id = Column(String(255), unique=True, nullable=True)
    password_hash = Column(String(255), nullable=False, default="")
    must_change_password = Column(Boolean, nullable=False, default=True)
    is_admin = Column(Boolean, nullable=False, default=False)
    is_agent = Column(Boolean, nullable=False, default=False)
    last_login_at = Column(DateTime, nullable=True)
    status = Column(String(32), nullable=False, default="active")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    commit_stats = relationship("CommitStat", back_populates="user")
    daily_stats = relationship("DailyStat", back_populates="user")
    department = relationship("Department", back_populates="users")
    ai_code_records = relationship("AICodeRecord", back_populates="user")
    auth_sessions = relationship("AuthSession", back_populates="user", cascade="all, delete-orphan")
    skills = relationship("Skill", back_populates="user")
    skill_stars = relationship("SkillStar", back_populates="user", cascade="all, delete-orphan")
    deletion_logs = relationship("CommitDeletionLog", back_populates="admin_user")

    __table_args__ = (
        Index("ix_users_git_name", "git_name"),
        Index("ix_users_email", "email", unique=True),
        Index("ix_users_department_id", "department_id"),
    )


class Skill(Base):
    """Skill 实体，保存用户创建的技能信息。"""

    __tablename__ = "skills"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False, unique=True)
    version = Column(String(50), nullable=False, default="")
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    description = Column(Text, nullable=False, default="")
    skill_md_content = Column(Text, nullable=True, default=None)
    path = Column(String(1024), nullable=False, default="")
    download_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="skills")
    labels = relationship("Label", secondary="skill_labels", back_populates="skills")
    stars = relationship("SkillStar", back_populates="skill", cascade="all, delete-orphan")
    visible_departments = relationship("SkillVisibleDepartment", back_populates="skill", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_skills_name", "name", unique=True),
        Index("ix_skills_user_id", "user_id"),
    )


class SkillStar(Base):
    """用户对 Skill 的收藏关系。"""

    __tablename__ = "skill_stars"

    id = Column(Integer, primary_key=True)
    skill_id = Column(Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    skill = relationship("Skill", back_populates="stars")
    user = relationship("User", back_populates="skill_stars")

    __table_args__ = (
        UniqueConstraint("skill_id", "user_id", name="uq_skill_stars_skill_user"),
        Index("ix_skill_stars_skill_id", "skill_id"),
        Index("ix_skill_stars_user_id", "user_id"),
    )


class Label(Base):
    """Skills 与项目共用的标签实体。"""

    __tablename__ = "labels"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False, unique=True)

    skills = relationship("Skill", secondary="skill_labels", back_populates="labels")
    project_labels = relationship("ProjectLabel", back_populates="label", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_labels_name", "name", unique=True),
    )


class SkillLabel(Base):
    """Skill 与标签的多对多关联实体。"""

    __tablename__ = "skill_labels"

    id = Column(Integer, primary_key=True)
    skill_id = Column(Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False)
    label_id = Column(Integer, ForeignKey("labels.id", ondelete="CASCADE"), nullable=False)

    __table_args__ = (
        UniqueConstraint("skill_id", "label_id", name="uq_skill_labels_skill_label"),
        Index("ix_skill_labels_skill_id", "skill_id"),
        Index("ix_skill_labels_label_id", "label_id"),
    )


class SkillVisibleDepartment(Base):
    """Skill 部门可见性关联实体。空关联表示全员可见。"""

    __tablename__ = "skill_visible_departments"

    id = Column(Integer, primary_key=True)
    skill_id = Column(Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)

    skill = relationship("Skill", back_populates="visible_departments")
    department = relationship("Department", back_populates="visible_to_departments")

    __table_args__ = (
        UniqueConstraint("skill_id", "department_id", name="uq_skill_visible_dept_skill_dept"),
        Index("ix_skill_visible_dept_skill_id", "skill_id"),
        Index("ix_skill_visible_dept_department_id", "department_id"),
    )


class ProjectLabel(Base):
    """项目名与标签的多对多关联实体。"""

    __tablename__ = "project_labels"

    id = Column(Integer, primary_key=True)
    project_name = Column(String(255), nullable=False)
    label_id = Column(Integer, ForeignKey("labels.id", ondelete="CASCADE"), nullable=False)

    label = relationship("Label", back_populates="project_labels")

    __table_args__ = (
        UniqueConstraint("project_name", "label_id", name="uq_project_labels_project_label"),
        Index("ix_project_labels_project_name", "project_name"),
        Index("ix_project_labels_label_id", "label_id"),
    )


class AuthSession(Base):
    """保存服务端会话，支持登出和密码修改后的主动失效。"""

    __tablename__ = "auth_sessions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    session_token_hash = Column(String(128), nullable=False, unique=True)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_accessed_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="auth_sessions")

    __table_args__ = (
        Index("ix_auth_sessions_user_id", "user_id"),
        Index("ix_auth_sessions_expires_at", "expires_at"),
        Index("ix_auth_sessions_token_hash", "session_token_hash", unique=True),
    )


class CommitStat(Base):
    """提交统计实体。"""

    __tablename__ = "commit_stats"

    id = Column(Integer, primary_key=True)
    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    commit_url = Column(String(1024), nullable=False, unique=True)
    patch_fingerprint = Column(String(64), nullable=False)
    committed_at = Column(DateTime, nullable=False)
    additions = Column(Integer, nullable=False, default=0)
    files_changed = Column(Integer, nullable=False, default=0)
    message = Column(Text)
    diff_content = Column(Text, nullable=False, default="")
    ai_generated_lines = Column(Integer, nullable=False, default=0)
    is_deleted = Column(Boolean, nullable=False, default=False)
    deleted_at = Column(DateTime, nullable=True)

    repo = relationship("Repo", back_populates="commit_stats")
    user = relationship("User", back_populates="commit_stats")
    file_diffs = relationship("CommitFileDiff", back_populates="commit", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint(
            "repo_id",
            "patch_fingerprint",
            name="uq_commit_stats_repo_patch_fingerprint",
        ),
        Index("ix_commit_stats_repo_user_time", "repo_id", "user_id", "committed_at"),
    )


class CommitFileDiff(Base):
    """保存提交中单个文件的新增行与 AI 命中位置。"""

    __tablename__ = "commit_file_diffs"

    id = Column(Integer, primary_key=True)
    commit_id = Column(Integer, ForeignKey("commit_stats.id"), nullable=False)
    file_path = Column(String(1024), nullable=False)
    added_lines_json = Column(Text, nullable=False, default="[]")
    ai_line_positions_json = Column(Text, nullable=False, default="[]")
    added_line_count = Column(Integer, nullable=False, default=0)
    ai_line_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    commit = relationship("CommitStat", back_populates="file_diffs")

    __table_args__ = (
        Index("ix_commit_file_diffs_commit_id", "commit_id"),
        UniqueConstraint(
            "commit_id",
            "file_path",
            name="uq_commit_file_diffs_commit_id_file_path",
        ),
        Index("ix_commit_file_diffs_created_at", "created_at"),
    )


class CommitDeletionLog(Base):
    """提交记录删除审计日志。"""

    __tablename__ = "commit_deletion_logs"

    id = Column(Integer, primary_key=True)
    submission_id = Column(String(64), unique=True, nullable=False)
    admin_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    admin_name = Column(String(255), nullable=False)
    reason = Column(Text, nullable=False)
    commit_ids_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    admin_user = relationship("User", back_populates="deletion_logs")

    __table_args__ = (
        Index("ix_deletion_logs_submission_id", "submission_id", unique=True),
        Index("ix_deletion_logs_admin_user_id", "admin_user_id"),
        Index("ix_deletion_logs_created_at", "created_at"),
    )


class DailyStat(Base):
    """每日提交统计实体。"""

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


class AICodeRecord(Base):
    """记录 AI 生成代码事件。"""

    __tablename__ = "ai_code_records"

    id = Column(Integer, primary_key=True)
    event_id = Column(String(64), unique=True, nullable=False)
    ai_tool = Column(String(50), nullable=False)
    timestamp = Column(DateTime, nullable=False)

    repo_id = Column(Integer, ForeignKey("repos.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    file_path = Column(String(512), nullable=False)

    diff_content = Column(Text, nullable=False)
    lines_added_total = Column(Integer, default=0)
    dedup_fingerprint = Column(String(64), nullable=True)

    status = Column(String(20), default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="ai_code_records")
    repo = relationship("Repo")
    lines = relationship("AICodeLine", back_populates="record", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("event_id", name="uq_ai_code_records_event_id"),
        Index("ix_ai_code_records_event_id", "event_id", unique=True),
        Index("ix_ai_code_records_dedup_time", "dedup_fingerprint", "timestamp"),
        Index("ix_ai_code_records_timestamp", "timestamp"),
        Index("ix_ai_code_records_repo_id", "repo_id"),
        Index("ix_ai_code_records_user_id", "user_id"),
    )


class AICodeLine(Base):
    """存储 AI 生成 diff 中的单行代码。"""

    __tablename__ = "ai_code_lines"

    id = Column(Integer, primary_key=True)
    record_id = Column(Integer, ForeignKey("ai_code_records.id"), nullable=False)
    line_number = Column(Integer, nullable=False)
    line_content = Column(Text, nullable=False)
    line_content_normalized = Column(Text, nullable=False)

    record = relationship("AICodeRecord", back_populates="lines")

    __table_args__ = (
        Index("ix_ai_code_lines_record_line", "record_id", "line_number"),
        Index("ix_ai_code_lines_normalized", "line_content_normalized"),
    )
