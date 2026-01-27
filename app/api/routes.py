from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.core.models import DailyStat
from app.domain.processor.service import get_monthly_avg

router = APIRouter()


@router.get("/metrics/monthly")
def get_monthly_metrics(
    months: int = Query(12, ge=1, le=36),
    session: Session = Depends(get_db_session),
) -> list[dict[str, Any]]:
    today = date.today()
    results: list[dict[str, Any]] = []

    repo_user_pairs = (
        session.query(DailyStat.repo_id, DailyStat.user_id).distinct().all()
    )

    for repo_id, user_id in repo_user_pairs:
        for offset in range(months):
            year = today.year
            month = today.month - offset
            while month <= 0:
                month += 12
                year -= 1

            avg = get_monthly_avg(session, repo_id, user_id, year, month)
            results.append(
                {
                    "repo_id": repo_id,
                    "user_id": user_id,
                    "month": f"{year:04d}-{month:02d}",
                    "avg_added": avg["avg_added"],
                    "avg_deleted": avg["avg_deleted"],
                }
            )

    return results
