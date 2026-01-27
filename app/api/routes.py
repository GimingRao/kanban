from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.core.models import Repo, User
from app.domain.processor.service import (
    get_repo_leaderboard,
    get_repo_monthly_metrics,
    get_repo_totals,
    get_repo_user_commits,
    list_repos,
)

router = APIRouter()


def _ensure_repo(session: Session, repo_id: int) -> None:
    # repo_id=-1 is a sentinel meaning "all repos".
    if repo_id == -1:
        return
    repo = session.get(Repo, repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repo not found")


def _validate_month_anchor(year: int | None, month: int | None) -> None:
    # Require both year and month together to avoid ambiguous windows.
    if (year is None) != (month is None):
        raise HTTPException(
            status_code=400, detail="year and month must be provided together"
        )


def _ensure_repo_user(session: Session, repo_id: int, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None or user.repo_id != repo_id:
        raise HTTPException(status_code=404, detail="User not found in repo")
    return user


def _ensure_global_user(session: Session, gitlab_user_id: int) -> None:
    stmt = select(User.id).where(User.gitlab_user_id == gitlab_user_id).limit(1)
    exists = session.execute(stmt).first()
    if not exists:
        raise HTTPException(status_code=404, detail="User not found")


@router.get("/repos")
def api_list_repos(session: Session = Depends(get_db_session)) -> list[dict[str, Any]]:
    return list_repos(session)


@router.get("/repos/{repo_id}/metrics/monthly")
def api_repo_monthly_metrics(
    repo_id: int = Path(..., ge=-1),
    months: int = Query(12, ge=1, le=36),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)
    return get_repo_monthly_metrics(
        session,
        repo_id=repo_id,
        months=months,
        year=year,
        month=month,
    )


@router.get("/repos/{repo_id}/leaderboard")
def api_repo_leaderboard(
    repo_id: int = Path(..., ge=-1),
    period: str = Query("month"),
    months: int = Query(1, ge=1, le=12),
    limit: int = Query(20, ge=1, le=100),
    sort: str = Query("net"),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    if period != "month":
        raise HTTPException(status_code=400, detail="Only period=month is supported")
    if sort not in {"net", "added", "commits", "per_workday"}:
        raise HTTPException(
            status_code=400, detail="sort must be net|added|commits|per_workday"
        )
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)
    return get_repo_leaderboard(
        session,
        repo_id=repo_id,
        months=months,
        limit=limit,
        sort=sort,
        year=year,
        month=month,
    )


@router.get("/repos/{repo_id}/totals")
def api_repo_totals(
    repo_id: int = Path(..., ge=-1),
    period: str = Query("month"),
    months: int = Query(1, ge=1, le=12),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    if period != "month":
        raise HTTPException(status_code=400, detail="Only period=month is supported")
    _validate_month_anchor(year, month)
    _ensure_repo(session, repo_id)
    return get_repo_totals(session, repo_id=repo_id, months=months, year=year, month=month)


@router.get("/repos/{repo_id}/users/{user_id}/commits")
def api_repo_user_commits(
    repo_id: int = Path(..., ge=-1),
    user_id: int = Path(..., ge=1),
    year: int | None = Query(None, ge=2000, le=2100),
    month: int | None = Query(None, ge=1, le=12),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    _validate_month_anchor(year, month)
    if year is None or month is None:
        raise HTTPException(status_code=400, detail="year and month are required")
    if repo_id == -1:
        _ensure_global_user(session, user_id)
    else:
        _ensure_repo(session, repo_id)
        _ensure_repo_user(session, repo_id, user_id)
    return get_repo_user_commits(
        session,
        repo_id=repo_id,
        user_id=user_id,
        year=year,
        month=month,
        page=page,
        page_size=page_size,
    )
