from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.core.models import CommitStat

router = APIRouter(prefix="/api/v1/commits", tags=["commit-ingest"])


class CommitExistsRequest(BaseModel):
    """批量查询 commit_url 是否已经入库。"""

    commit_urls: list[str]

    @field_validator("commit_urls")
    @classmethod
    def validate_commit_urls(cls, value: list[str]) -> list[str]:
        """确保请求中至少包含一个有效的 commit_url。"""
        normalized = [item.strip() for item in value if item and item.strip()]
        if not normalized:
            raise ValueError("commit_urls must not be empty")
        return normalized


class CommitExistsResponse(BaseModel):
    """返回主服务中已存在的 commit_url 列表。"""

    existing_commit_urls: list[str]


@router.post("/exists", response_model=CommitExistsResponse)
def check_commits_exist(
    payload: CommitExistsRequest,
    session: Session = Depends(get_db_session),
) -> CommitExistsResponse:
    """批量查询指定 commit_url 是否已经存在于主服务数据库中。"""
    stmt = select(CommitStat.commit_url).where(CommitStat.commit_url.in_(payload.commit_urls))
    existing_commit_urls = session.execute(stmt).scalars().all()
    return CommitExistsResponse(existing_commit_urls=existing_commit_urls)
