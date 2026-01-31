"""Unit tests for AI Code Cleanup Monitoring Metrics.

This module tests the metrics collection and reporting for cleanup operations,
including execution time, deletion counts, and operation status.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Generator
from unittest.mock import MagicMock, patch

import pytest

from app.domain.ai_code_cleanup.monitor import (
    CleanupMetrics,
    get_cleanup_metrics,
    log_cleanup_history,
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def reset_global_metrics() -> Generator[None, None, None]:
    """Reset the global metrics singleton before and after each test.

    Yields:
        None
    """
    import app.domain.ai_code_cleanup.monitor as monitor_module

    original_metrics = monitor_module._current_metrics
    monitor_module._current_metrics = None

    yield

    monitor_module._current_metrics = original_metrics


# =============================================================================
# CleanupMetrics Tests
# =============================================================================


class TestCleanupMetrics:
    """Test cases for CleanupMetrics dataclass."""

    def test_initial_values(self) -> None:
        """Test initial metric values."""
        metrics = CleanupMetrics()

        assert metrics.operation_id != ""
        assert metrics.start_time is None
        assert metrics.end_time is None
        assert metrics.duration_seconds is None
        assert metrics.success is None
        assert metrics.dry_run is False
        assert metrics.pre_cleanup_counts == {}
        assert metrics.total_records_eligible == 0
        assert metrics.deleted_counts == {}
        assert metrics.total_records_deleted == 0
        assert metrics.orphaned_lines_deleted == 0
        assert metrics.batch_count == 0
        assert metrics.records_per_second is None
        assert metrics.error_message is None

    def test_custom_initialization(self) -> None:
        """Test initialization with custom values."""
        now = datetime.utcnow()
        metrics = CleanupMetrics(
            operation_id="test_op_001",
            start_time=now,
            end_time=now + timedelta(seconds=10),
            duration_seconds=10.0,
            success=True,
            dry_run=True,
        )

        assert metrics.operation_id == "test_op_001"
        assert metrics.start_time == now
        assert metrics.end_time == now + timedelta(seconds=10)
        assert metrics.duration_seconds == 10.0
        assert metrics.success is True
        assert metrics.dry_run is True

    def test_start_operation(self) -> None:
        """Test start_operation method."""
        metrics = CleanupMetrics()

        metrics.start_operation()

        assert metrics.start_time is not None
        assert isinstance(metrics.start_time, datetime)
        assert metrics.success is None
        assert metrics.error_message is None

    def test_complete_operation_success(self) -> None:
        """Test complete_operation with success=True."""
        metrics = CleanupMetrics()
        metrics.start_operation()

        # Simulate some work
        import time
        time.sleep(0.01)

        metrics.complete_operation(success=True)

        assert metrics.end_time is not None
        assert metrics.success is True
        assert metrics.duration_seconds is not None
        assert metrics.duration_seconds >= 0.01

    def test_complete_operation_failure(self) -> None:
        """Test complete_operation with success=False."""
        metrics = CleanupMetrics()
        metrics.start_operation()

        metrics.complete_operation(
            success=False,
            error_message="Database connection failed"
        )

        assert metrics.end_time is not None
        assert metrics.success is False
        assert metrics.error_message == "Database connection failed"
        assert metrics.duration_seconds is not None

    def test_complete_operation_without_start(self) -> None:
        """Test complete_operation without calling start_operation.

        When start_time is None, duration_seconds remains None.
        """
        metrics = CleanupMetrics()

        metrics.complete_operation(success=True)

        assert metrics.end_time is not None
        assert metrics.success is True
        # duration_seconds is None when start_time is None
        assert metrics.duration_seconds is None
        assert metrics.records_per_second is None

    def test_set_pre_cleanup_counts(self) -> None:
        """Test set_pre_cleanup_counts method."""
        metrics = CleanupMetrics()

        counts = {
            "fully_matched": 100,
            "partially_matched": 50,
            "pending": 25,
        }

        metrics.set_pre_cleanup_counts(counts)

        assert metrics.pre_cleanup_counts == counts
        assert metrics.pre_cleanup_counts is not counts  # Should be a copy

    def test_set_total_records_eligible(self) -> None:
        """Test set_total_records_eligible method."""
        metrics = CleanupMetrics()

        metrics.set_total_records_eligible(500)

        assert metrics.total_records_eligible == 500

    def test_add_deleted_records_single_status(self) -> None:
        """Test add_deleted_records for a single status."""
        metrics = CleanupMetrics()

        metrics.add_deleted_records("fully_matched", 100)

        assert metrics.deleted_counts == {"fully_matched": 100}
        assert metrics.total_records_deleted == 100

    def test_add_deleted_records_multiple_statuses(self) -> None:
        """Test add_deleted_records for multiple statuses."""
        metrics = CleanupMetrics()

        metrics.add_deleted_records("fully_matched", 100)
        metrics.add_deleted_records("partially_matched", 50)
        metrics.add_deleted_records("fully_matched", 25)

        assert metrics.deleted_counts == {
            "fully_matched": 125,
            "partially_matched": 50
        }
        assert metrics.total_records_deleted == 175

    def test_set_orphaned_lines_deleted(self) -> None:
        """Test set_orphaned_lines_deleted method."""
        metrics = CleanupMetrics()

        metrics.set_orphaned_lines_deleted(42)

        assert metrics.orphaned_lines_deleted == 42

    def test_increment_batch_count(self) -> None:
        """Test increment_batch_count method."""
        metrics = CleanupMetrics()

        assert metrics.batch_count == 0

        metrics.increment_batch_count()
        assert metrics.batch_count == 1

        metrics.increment_batch_count()
        metrics.increment_batch_count()
        assert metrics.batch_count == 3

    def test_records_per_second_calculation(self) -> None:
        """Test records_per_second is calculated correctly."""
        metrics = CleanupMetrics()
        metrics.start_operation()

        # Simulate deletion of 1000 records
        metrics.total_records_deleted = 1000

        # Complete operation after 0.5 seconds
        import time
        time.sleep(0.5)

        metrics.complete_operation(success=True)

        assert metrics.records_per_second is not None
        assert metrics.records_per_second > 0
        # Should be approximately 2000 records/second
        assert 1000 < metrics.records_per_second < 5000

    def test_records_per_second_no_deletions(self) -> None:
        """Test records_per_second is None when no deletions."""
        metrics = CleanupMetrics()
        metrics.start_operation()

        import time
        time.sleep(0.1)

        metrics.complete_operation(success=True)

        # No records deleted, so records_per_second should be None
        assert metrics.records_per_second is None

    def test_records_per_second_zero_duration(self) -> None:
        """Test records_per_second when duration is zero."""
        metrics = CleanupMetrics()

        # Manually set values to simulate zero duration
        now = datetime.utcnow()
        metrics.start_time = now
        metrics.end_time = now
        metrics.total_records_deleted = 100

        metrics.complete_operation(success=True)

        # Duration is zero, so records_per_second should be None
        assert metrics.records_per_second is None

    def test_get_summary(self) -> None:
        """Test get_summary returns correct dictionary."""
        now = datetime.utcnow()
        metrics = CleanupMetrics(
            operation_id="test_op_001",
            dry_run=False,
        )
        metrics.start_time = now
        metrics.end_time = now + timedelta(seconds=5)
        metrics.success = True
        metrics.duration_seconds = 5.0
        metrics.set_pre_cleanup_counts({"fully_matched": 100})
        metrics.add_deleted_records("fully_matched", 100)

        summary = metrics.get_summary()

        assert summary["operation_id"] == "test_op_001"
        assert summary["start_time"] == now.isoformat()
        assert summary["end_time"] == (now + timedelta(seconds=5)).isoformat()
        assert summary["duration_seconds"] == 5.0
        assert summary["success"] is True
        assert summary["dry_run"] is False
        assert summary["pre_cleanup_counts"] == {"fully_matched": 100}
        assert summary["total_records_eligible"] == 0
        assert summary["deleted_counts"] == {"fully_matched": 100}
        assert summary["total_records_deleted"] == 100
        assert summary["orphaned_lines_deleted"] == 0
        assert summary["batch_count"] == 0
        assert summary["error_message"] is None

    def test_get_summary_with_none_dates(self) -> None:
        """Test get_summary with None dates."""
        metrics = CleanupMetrics()

        summary = metrics.get_summary()

        assert summary["start_time"] is None
        assert summary["end_time"] is None
        assert summary["duration_seconds"] is None

    def test_get_formatted_summary_success(self) -> None:
        """Test get_formatted_summary for successful operation."""
        now = datetime.utcnow()
        metrics = CleanupMetrics(
            operation_id="test_op_001",
            start_time=now,
            end_time=now + timedelta(seconds=10),
            duration_seconds=10.0,
            success=True,
        )
        metrics.set_pre_cleanup_counts({"fully_matched": 100, "pending": 25})
        metrics.add_deleted_records("fully_matched", 100)
        metrics.set_orphaned_lines_deleted(10)
        metrics.batch_count = 5

        formatted = metrics.get_formatted_summary()

        assert "Cleanup Operation Summary: test_op_001" in formatted
        assert "Status: SUCCESS" in formatted
        assert "Duration: 10.00 seconds" in formatted
        assert "Pre-Cleanup Counts:" in formatted
        assert "fully_matched: 100" in formatted
        assert "pending: 25" in formatted
        assert "Total Eligible: 0" in formatted
        assert "Deleted Records:" in formatted
        assert "fully_matched: 100" in formatted
        assert "Total Deleted: 100" in formatted
        assert "Orphaned Lines Deleted: 10" in formatted
        assert "Batch Count: 5" in formatted

    def test_get_formatted_summary_in_progress(self) -> None:
        """Test get_formatted_summary for in-progress operation."""
        metrics = CleanupMetrics()
        metrics.start_operation()
        metrics.success = None

        formatted = metrics.get_formatted_summary()

        assert "Status: IN_PROGRESS" in formatted

    def test_get_formatted_summary_failed(self) -> None:
        """Test get_formatted_summary for failed operation."""
        metrics = CleanupMetrics()
        metrics.start_operation()
        metrics.complete_operation(
            success=False,
            error_message="Connection timeout"
        )

        formatted = metrics.get_formatted_summary()

        assert "Status: FAILED" in formatted
        assert "Error:" in formatted
        assert "Connection timeout" in formatted

    def test_get_formatted_summary_with_deletion_rate(self) -> None:
        """Test get_formatted_summary includes deletion rate."""
        metrics = CleanupMetrics()
        metrics.start_operation()
        metrics.total_records_deleted = 1000
        metrics.records_per_second = 500.0
        metrics.complete_operation(success=True)

        formatted = metrics.get_formatted_summary()

        assert "Deletion Rate: 500.00 records/second" in formatted

    def test_get_formatted_summary_no_deletion_rate(self) -> None:
        """Test get_formatted_summary without deletion rate."""
        metrics = CleanupMetrics()
        metrics.start_operation()
        metrics.complete_operation(success=True)

        formatted = metrics.get_formatted_summary()

        # Should not have deletion rate line
        assert "Deletion Rate:" not in formatted

    def test_log_metrics(self, caplog: pytest.LogCaptureContext) -> None:
        """Test log_metrics logs the summary.

        Args:
            caplog: Pytest fixture for capturing log output.
        """
        metrics = CleanupMetrics(operation_id="test_log")
        metrics.start_operation()
        metrics.complete_operation(success=True)

        with caplog.at_level("INFO"):
            metrics.log_metrics()

        assert "Cleanup Operation Summary: test_log" in caplog.text
        assert "Status: SUCCESS" in caplog.text

    def test_operation_id_is_unique(self) -> None:
        """Test that operation_id is unique for each instance."""
        import time

        metrics1 = CleanupMetrics()

        # Ensure different timestamp
        time.sleep(0.01)

        metrics2 = CleanupMetrics()

        time.sleep(0.01)

        metrics3 = CleanupMetrics()

        # All operation_ids should be different
        assert metrics1.operation_id != metrics2.operation_id
        assert metrics2.operation_id != metrics3.operation_id
        assert metrics1.operation_id != metrics3.operation_id

    def test_full_operation_lifecycle(self) -> None:
        """Test complete lifecycle of a cleanup operation."""
        import time

        metrics = CleanupMetrics(operation_id="lifecycle_test")

        # Start
        metrics.start_operation()
        assert metrics.start_time is not None

        # Set pre-cleanup data
        metrics.set_pre_cleanup_counts({
            "fully_matched": 1000,
            "pending": 100
        })
        metrics.set_total_records_eligible(1000)

        # Simulate batch processing
        for i in range(5):
            metrics.add_deleted_records("fully_matched", 200)
            metrics.increment_batch_count()

        # Set orphaned lines
        metrics.set_orphaned_lines_deleted(50)

        # Add small delay to ensure duration > 0
        time.sleep(0.01)

        # Complete
        metrics.complete_operation(success=True)

        # Verify all metrics
        assert metrics.total_records_deleted == 1000
        assert metrics.batch_count == 5
        assert metrics.orphaned_lines_deleted == 50
        assert metrics.success is True
        assert metrics.duration_seconds is not None
        assert metrics.duration_seconds >= 0.01
        # records_per_second should be calculated since duration > 0
        assert metrics.records_per_second is not None
        assert metrics.records_per_second > 0


# =============================================================================
# get_cleanup_metrics Tests
# =============================================================================


class TestGetCleanupMetrics:
    """Test cases for get_cleanup_metrics function."""

    def test_get_metrics_default(self, reset_global_metrics: None) -> None:
        """Test getting metrics with default values.

        Args:
            reset_global_metrics: Fixture to reset global metrics.
        """
        metrics = get_cleanup_metrics()

        assert isinstance(metrics, CleanupMetrics)
        assert metrics.dry_run is False
        assert metrics.operation_id.startswith("cleanup_")

    def test_get_metrics_with_operation_id(
        self, reset_global_metrics: None
    ) -> None:
        """Test getting metrics with custom operation ID.

        Args:
            reset_global_metrics: Fixture to reset global metrics.
        """
        metrics = get_cleanup_metrics(operation_id="custom_op_123")

        assert metrics.operation_id == "custom_op_123"

    def test_get_metrics_with_dry_run(
        self, reset_global_metrics: None
    ) -> None:
        """Test getting metrics with dry_run enabled.

        Args:
            reset_global_metrics: Fixture to reset global metrics.
        """
        metrics = get_cleanup_metrics(dry_run=True)

        assert metrics.dry_run is True

    def test_get_metrics_singleton_behavior(
        self, reset_global_metrics: None
    ) -> None:
        """Test that get_cleanup_metrics creates a new instance each time.

        Args:
            reset_global_metrics: Fixture to reset global metrics.
        """
        metrics1 = get_cleanup_metrics()

        import time
        time.sleep(0.01)

        metrics2 = get_cleanup_metrics()

        # Should create new instance (not a true singleton)
        assert metrics1 is not metrics2
        assert metrics1.operation_id != metrics2.operation_id

    def test_get_metrics_custom_params(
        self, reset_global_metrics: None
    ) -> None:
        """Test getting metrics with both custom parameters.

        Args:
            reset_global_metrics: Fixture to reset global metrics.
        """
        metrics = get_cleanup_metrics(
            operation_id="daily_cleanup_001",
            dry_run=True
        )

        assert metrics.operation_id == "daily_cleanup_001"
        assert metrics.dry_run is True

    def test_get_metrics_returns_clean_instance(
        self, reset_global_metrics: None
    ) -> None:
        """Test that get_cleanup_metrics returns a clean instance.

        Args:
            reset_global_metrics: Fixture to reset global metrics.
        """
        metrics1 = get_cleanup_metrics()
        metrics1.start_operation()
        metrics1.add_deleted_records("fully_matched", 100)

        # Get new metrics - should be clean
        metrics2 = get_cleanup_metrics()

        assert metrics2.start_time is None
        assert metrics2.total_records_deleted == 0
        assert metrics2.deleted_counts == {}


# =============================================================================
# log_cleanup_history Tests
# =============================================================================


class TestLogCleanupHistory:
    """Test cases for log_cleanup_history function."""

    def test_log_cleanup_history_basic(
        self, caplog: pytest.LogCaptureContext
    ) -> None:
        """Test basic logging of cleanup history.

        Args:
            caplog: Pytest fixture for capturing log output.
        """
        metrics = CleanupMetrics(operation_id="history_test")
        metrics.start_operation()
        metrics.add_deleted_records("fully_matched", 100)
        metrics.complete_operation(success=True)

        with caplog.at_level("INFO"):
            log_cleanup_history(metrics)

        assert "[Cleanup History]" in caplog.text
        assert "history_test" in caplog.text

    def test_log_cleanup_history_with_summary_dict(
        self, caplog: pytest.LogCaptureContext
    ) -> None:
        """Test that log_cleanup_history includes summary dict.

        Args:
            caplog: Pytest fixture for capturing log output.
        """
        metrics = CleanupMetrics(operation_id="dict_test")
        metrics.start_operation()
        metrics.total_records_deleted = 50
        metrics.complete_operation(success=True)

        summary = metrics.get_summary()

        with caplog.at_level("INFO"):
            log_cleanup_history(metrics)

        assert "total_records_deleted" in caplog.text
        assert "50" in caplog.text

    def test_log_cleanup_history_failed_operation(
        self, caplog: pytest.LogCaptureContext
    ) -> None:
        """Test logging of failed cleanup operation.

        Args:
            caplog: Pytest fixture for capturing log output.
        """
        metrics = CleanupMetrics(operation_id="failed_test")
        metrics.start_operation()
        metrics.complete_operation(
            success=False,
            error_message="Database error"
        )

        with caplog.at_level("INFO"):
            log_cleanup_history(metrics)

        assert "false" in caplog.text.lower()
        assert "Database error" in caplog.text
