from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class CommitDiffEvent(BaseModel):
    """单文件 diff 事件。"""

    file_path: str
    old_path: str | None = None
    new_path: str | None = None
    diff: str = ""


class CommitAuthorEvent(BaseModel):
    """提交作者信息。"""

    name: str | None = None
    email: str | None = None


class CommitInfoEvent(BaseModel):
    """提交主体信息。"""

    url: str
    message: str | None = None
    committed_at: datetime


class RepoEvent(BaseModel):
    """仓库信息。"""

    key: str
    url: str
    project_name: str | None = None


class CommitEvent(BaseModel):
    """发送到下游系统的标准化提交事件。"""

    event_id: str
    source: str = "gitlab-webhook"
    repo: RepoEvent
    commit: CommitInfoEvent
    author: CommitAuthorEvent
    diffs: list[CommitDiffEvent]

    @field_validator("diffs")
    @classmethod
    def validate_diffs(cls, value: list[CommitDiffEvent]) -> list[CommitDiffEvent]:
        """要求至少包含一个 diff。"""
        if not value:
            raise ValueError("diffs must not be empty")
        return value


class CommitEventBatch(BaseModel):
    """下游批量投递载荷。"""

    events: list[CommitEvent]


class GitLabPushContext(BaseModel):
    """Webhook 基础上下文。"""

    event_name: str
    delivery_id: str
    project_web_url: str
    before: str | None = None
    after: str | None = None
    branch: str | None = None
    commit_shas: list[str] = Field(default_factory=list)
    total_commits_count: int = 0
