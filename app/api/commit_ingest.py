from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.domain.commit_ingest import ingest_commit_events
from app.domain.commit_ingest.service import CommitDiffPayload, CommitEventPayload

router = APIRouter(prefix="/api/v1/commits", tags=["commit-ingest"])


class RepoPayload(BaseModel):
    name: str
    url: str | None = None


class CommitPayload(BaseModel):
    url: str
    message: str | None = None
    committed_at: datetime


class AuthorPayload(BaseModel):
    name: str | None = None
    email: str | None = None


class DiffPayload(BaseModel):
    file_path: str
    old_path: str | None = None
    new_path: str | None = None
    diff: str = Field(default="")


class CommitIngestEventPayload(BaseModel):
    event_id: str
    source: str | None = None
    repo: RepoPayload
    commit: CommitPayload
    author: AuthorPayload
    diffs: list[DiffPayload]

    @field_validator("diffs")
    @classmethod
    def validate_diffs(cls, value: list[DiffPayload]) -> list[DiffPayload]:
        if not value:
            raise ValueError("diffs must not be empty")
        return value


class CommitIngestRequest(BaseModel):
    events: list[CommitIngestEventPayload]

    @field_validator("events")
    @classmethod
    def validate_events(cls, value: list[CommitIngestEventPayload]) -> list[CommitIngestEventPayload]:
        if not value:
            raise ValueError("events must not be empty")
        return value


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
def ingest_commits(
    payload: CommitIngestRequest,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        events = [
            CommitEventPayload(
                event_id=item.event_id,
                repo_name=item.repo.name,
                repo_url=item.repo.url,
                commit_url=item.commit.url,
                message=item.commit.message,
                committed_at=item.commit.committed_at,
                author_name=item.author.name,
                author_email=item.author.email,
                diffs=[
                    CommitDiffPayload(
                        file_path=diff.file_path,
                        old_path=diff.old_path,
                        new_path=diff.new_path,
                        diff=diff.diff,
                    )
                    for diff in item.diffs
                ],
            )
            for item in payload.events
        ]
        result = ingest_commit_events(session, events)
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="commit ingest failed") from exc

    return {
        "received": result.received,
        "processed": result.processed,
        "duplicates": result.duplicates,
        "failed": result.failed,
    }
