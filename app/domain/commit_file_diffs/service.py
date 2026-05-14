from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.models import CommitFileDiff

logger = logging.getLogger(__name__)


def cleanup_expired_commit_file_diffs(
    session: Session,
    *,
    retention_days: int = 30,
) -> int:
    """Delete CommitFileDiff records older than retention_days. Returns count deleted."""
    cutoff = datetime.utcnow() - timedelta(days=retention_days)
    count = (
        session.query(CommitFileDiff)
        .filter(CommitFileDiff.created_at < cutoff)
        .delete(synchronize_session=False)
    )
    if count > 0:
        logger.info(
            "Cleaned up %s expired commit_file_diffs (cutoff: %s)",
            count,
            cutoff.isoformat(),
        )
    return count
