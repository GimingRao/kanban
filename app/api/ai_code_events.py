from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.domain.ai_code_consumer.parser import MessageParser
from app.domain.ai_code_consumer.storage import Storage

router = APIRouter(prefix="/api/v1/ai-code-events", tags=["ai-code-events"])


class GitPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    repo_name: str
    user_name: str | None = Field(default=None, alias="user.name")
    user_email: str | None = Field(default=None, alias="user.email")


class FilePayload(BaseModel):
    path: str
    operation: str | None = None


class ChangesPayload(BaseModel):
    added_content: str
    added: int | None = None
    removed: int | None = None


class AICodeEventPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    event_id: str
    timestamp: str | int | float | None = None
    source: str | None = None
    ai_tool: str | None = None
    worker_id: str | None = None
    git: GitPayload
    file: FilePayload
    changes: ChangesPayload
    metadata: dict[str, Any] | None = None


def _payload_to_parser_dict(payload: AICodeEventPayload) -> dict[str, Any]:
    data = payload.model_dump(mode="python", by_alias=True)
    return data


@router.post("", status_code=status.HTTP_201_CREATED)
def ingest_ai_code_event(
    payload: AICodeEventPayload,
    response: Response,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    parser = MessageParser()
    parsed = parser.parse_payload(_payload_to_parser_dict(payload))

    if parsed.is_discarded:
        response.status_code = status.HTTP_202_ACCEPTED
        return {
            "status": "discarded",
            "reason": parsed.discard_reason,
            "event_id": parsed.event_id,
        }

    if not parsed.is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "status": "invalid",
                "errors": parsed.validation_errors,
                "event_id": parsed.event_id,
            },
        )

    storage = Storage()
    record = storage.store_ai_code_event(session, parsed)
    if record is None:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"status": "duplicate", "event_id": parsed.event_id},
        )

    session.commit()
    return {
        "status": "stored",
        "event_id": record.event_id,
        "record_id": record.id,
        "user_id": record.user_id,
        "repo_id": record.repo_id,
        "lines_added_total": record.lines_added_total,
    }
