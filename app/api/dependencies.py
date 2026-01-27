from __future__ import annotations

from collections.abc import Generator

from sqlalchemy.orm import Session

from app.core.db import get_session


def get_db_session() -> Generator[Session, None, None]:
    # Thin wrapper keeps the dependency name stable within the API layer.
    yield from get_session()
