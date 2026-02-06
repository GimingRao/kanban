from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.domain.webhook import process_gitlab_push_webhook

router = APIRouter(prefix="/webhooks/gitlab", tags=["webhooks"])


@router.post("/push")
async def api_gitlab_push_webhook(
    request: Request,
    response: Response,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="invalid JSON payload") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be a JSON object")

    headers = {k.lower(): v for k, v in request.headers.items()}
    outcome = process_gitlab_push_webhook(
        headers=headers,
        payload=payload,
        session=session,
    )
    if outcome.status_code >= 400:
        raise HTTPException(status_code=outcome.status_code, detail=outcome.message)
    response.status_code = outcome.status_code

    return {
        "status": outcome.status,
        "message": outcome.message,
        "processed_commits": outcome.processed_commits,
    }
