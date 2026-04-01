from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.domain.ai_code_events import (
    AICodeEventParser,
    KafkaRuntimeError,
    get_ai_code_event_producer,
)

router = APIRouter(prefix="/api/v1/ai-code-events", tags=["ai-code-events"])
logger = logging.getLogger(__name__)


class GitPayload(BaseModel):
    """AI 代码事件中的 Git 上下文字段。"""

    model_config = ConfigDict(populate_by_name=True)

    repo_name: str | None = None
    remote_url: str | None = None
    user_name: str | None = Field(default=None, alias="user.name")
    user_email: str | None = Field(default=None, alias="user.email")


class FilePayload(BaseModel):
    """AI 代码事件中的文件变更字段。"""

    path: str
    operation: str | None = None


class ChangesPayload(BaseModel):
    """AI 代码事件中的代码变更字段。"""

    added_content: str
    added: int | None = None
    removed: int | None = None


class AICodeEventPayload(BaseModel):
    """AI 代码事件 HTTP 入口的请求体。"""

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
    """把 Pydantic 请求对象转换为可投递的字典。"""
    return payload.model_dump(mode="python", by_alias=True)


def _build_ai_event_key(payload: dict[str, Any]) -> str | None:
    """为 AI 事件构造稳定分区 key。"""
    git_payload = payload.get("git")
    if not isinstance(git_payload, dict):
        return None

    user_email = git_payload.get("user.email")
    if not user_email:
        return None
    return str(user_email)


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def ingest_ai_code_event(
    payload: AICodeEventPayload,
    response: Response,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """接收单条 AI 代码事件，并在前置校验后写入共享 Kafka Topic。"""
    del response, session

    payload_dict = _payload_to_parser_dict(payload)
    parsed = AICodeEventParser().parse_payload(
        payload_dict,
        raw_payload=payload_dict,
        fallback_event_id=payload.event_id,
    )

    if parsed.is_discarded:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "status": "discarded",
                "reason": parsed.discard_reason or "Business-discarded: unknown",
            },
        )
    if not parsed.is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "status": "invalid",
                "errors": parsed.validation_errors,
            },
        )

    try:
        producer = get_ai_code_event_producer()
        producer.publish_event(
            event="ai.code",
            body=payload_dict,
            key=_build_ai_event_key(payload_dict),
        )
    except KafkaRuntimeError as exc:
        logger.error("Kafka runtime error during ai code event enqueue: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "unavailable", "message": str(exc)},
        ) from exc
    except Exception as exc:
        logger.error("Unexpected error during ai code event enqueue: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="ai code event enqueue failed") from exc

    return {"status": "queued", "event_id": payload.event_id}
