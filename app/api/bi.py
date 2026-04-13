"""BI overview API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.domain.bi.models import AIHomeOverviewResponse
from app.domain.bi.service import get_ai_home_overview

router = APIRouter(prefix="/bi", tags=["bi"])


@router.get("/home/ai-overview", response_model=AIHomeOverviewResponse)
def get_ai_home_overview_endpoint(session: Session = Depends(get_db_session)) -> dict[str, Any]:
    """Return the AI BI home overview payload."""
    return get_ai_home_overview(session)
