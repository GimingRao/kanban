"""Example usage of AI Code Cleanup module.

This script demonstrates how to use the ai_code_cleanup module for
cleaning up expired AI-generated code records.
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.db import get_session
from app.domain.ai_code_cleanup import (
    AICodeCleanupConfig,
    cleanup_expired_ai_code_records,
    cleanup_expired_ai_lines,
    get_cleanup_config,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def main() -> None:
    """Main entry point for example cleanup usage."""
    # Example 1: Get default configuration
    config = get_cleanup_config()
    logger.info(f"Default config: retention={config.cleanup_retention_days} days")

    # Example 2: Override configuration
    custom_config = get_cleanup_config(
        retention_days=90,
        dry_run=True,
    )
    logger.info(
        f"Custom config: retention={custom_config.cleanup_retention_days} days, "
        f"dry_run={custom_config.cleanup_dry_run}"
    )

    # Example 3: Perform cleanup (dry run)
    with next(get_session()) as session:
        try:
            metrics = cleanup_expired_ai_code_records(
                session,
                retention_days=60,
                dry_run=True,  # Safe dry run mode
            )

            # Log metrics summary
            metrics.log_metrics()

            # Print formatted summary
            print("\n" + metrics.get_formatted_summary())

        except Exception as e:
            logger.error(f"Cleanup failed: {e}")
            raise

    # Example 4: Clean up orphaned lines
    with next(get_session()) as session:
        try:
            metrics = cleanup_expired_ai_lines(
                session,
                retention_days=60,
                dry_run=True,
            )
            logger.info(
                f"Orphaned lines cleanup: "
                f"{metrics.orphaned_lines_deleted} lines found"
            )
        except Exception as e:
            logger.error(f"Orphaned lines cleanup failed: {e}")
            raise


if __name__ == "__main__":
    main()
