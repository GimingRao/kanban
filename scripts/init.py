from __future__ import annotations

import logging

from app.core.config import RepoConfig, get_settings
from app.domain.scheduler.service import _run_for_repo


def _configure_logging(settings) -> None:
    logging_settings = getattr(settings, "logging", None)
    level = getattr(logging_settings, "level", "INFO") if logging_settings else "INFO"
    fmt = (
        getattr(logging_settings, "format", "%(asctime)s - %(levelname)s - %(message)s")
        if logging_settings
        else "%(asctime)s - %(levelname)s - %(message)s"
    )
    logging.basicConfig(level=level, format=fmt)


def main() -> None:
    settings = get_settings()
    _configure_logging(settings)

    repos = settings.repos
    if not repos:
        logging.warning("no repos configured; nothing to backfill")
        return

    for repo in repos:
        try:
            logging.info("backfill start repo=%s", repo.name)
            _run_for_repo(repo)
            logging.info("backfill done repo=%s", repo.name)
        except Exception:
            logging.exception("backfill failed repo=%s", repo.name)


if __name__ == "__main__":
    main()
