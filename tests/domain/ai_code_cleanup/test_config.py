"""Unit tests for AI Code Cleanup Configuration.

This module tests the configuration class for AI code cleanup operations,
including default values, environment variable overrides, and parameter
overrides.
"""

from __future__ import annotations

import os
from typing import Generator

import pytest

from app.domain.ai_code_cleanup.config import (
    AICodeCleanupConfig,
    get_cleanup_config,
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def reset_global_config() -> Generator[None, None, None]:
    """Reset the global config singleton before and after each test.

    Yields:
        None
    """
    # Clear the global config before test
    import app.domain.ai_code_cleanup.config as config_module

    original_config = config_module._cleanup_config
    config_module._cleanup_config = None

    yield

    # Restore original config
    config_module._cleanup_config = original_config


@pytest.fixture
def clear_env_vars() -> Generator[None, None, None]:
    """Clear environment variables before and after each test.

    Yields:
        None
    """
    env_vars = [
        "AI_CLEANUP_RETENTION_DAYS",
        "AI_CLEANUP_INTERVAL_HOURS",
        "AI_CLEANUP_CRON",
        "AI_CLEANUP_BATCH_SIZE",
        "AI_CLEANUP_DRY_RUN",
    ]

    # Store original values and clear
    original_values = {}
    for var in env_vars:
        original_values[var] = os.environ.get(var)
        if var in os.environ:
            del os.environ[var]

    yield

    # Restore original values
    for var, value in original_values.items():
        if value is not None:
            os.environ[var] = value
        elif var in os.environ:
            del os.environ[var]


# =============================================================================
# AICodeCleanupConfig Tests
# =============================================================================


class TestAICodeCleanupConfig:
    """Test cases for AICodeCleanupConfig dataclass."""

    def test_default_values(self, reset_global_config: None) -> None:
        """Test configuration with default values.

        Args:
            reset_global_config: Fixture to reset global config.
        """
        config = AICodeCleanupConfig()

        assert config.cleanup_retention_days == 60
        assert config.cleanup_interval_hours == 24
        assert config.cleanup_cron == "0 3 * * *"
        assert config.cleanup_batch_size == 1000
        assert config.cleanup_dry_run is False
        assert config.cleanup_status_filter == ["fully_matched"]

    def test_custom_values(self, reset_global_config: None) -> None:
        """Test configuration with custom values.

        Args:
            reset_global_config: Fixture to reset global config.
        """
        config = AICodeCleanupConfig(
            cleanup_retention_days=90,
            cleanup_interval_hours=12,
            cleanup_cron="0 2 * * *",
            cleanup_batch_size=500,
            cleanup_dry_run=True,
            cleanup_status_filter=["pending", "fully_matched"],
        )

        assert config.cleanup_retention_days == 90
        assert config.cleanup_interval_hours == 12
        assert config.cleanup_cron == "0 2 * * *"
        assert config.cleanup_batch_size == 500
        assert config.cleanup_dry_run is True
        assert config.cleanup_status_filter == ["pending", "fully_matched"]

    def test_default_status_filter(self, reset_global_config: None) -> None:
        """Test that status filter defaults to ['fully_matched'].

        Args:
            reset_global_config: Fixture to reset global config.
        """
        config = AICodeCleanupConfig()

        assert config.cleanup_status_filter is not None
        assert config.cleanup_status_filter == ["fully_matched"]

    def test_invalid_retention_days_raises_error(
        self, reset_global_config: None
    ) -> None:
        """Test that invalid retention_days raises ValueError.

        Args:
            reset_global_config: Fixture to reset global config.
        """
        with pytest.raises(ValueError, match="cleanup_retention_days must be positive"):
            AICodeCleanupConfig(cleanup_retention_days=0)

        with pytest.raises(ValueError, match="cleanup_retention_days must be positive"):
            AICodeCleanupConfig(cleanup_retention_days=-30)

    def test_invalid_interval_hours_raises_error(
        self, reset_global_config: None
    ) -> None:
        """Test that invalid interval_hours raises ValueError.

        Args:
            reset_global_config: Fixture to reset global config.
        """
        with pytest.raises(ValueError, match="cleanup_interval_hours must be positive"):
            AICodeCleanupConfig(cleanup_interval_hours=0)

        with pytest.raises(ValueError, match="cleanup_interval_hours must be positive"):
            AICodeCleanupConfig(cleanup_interval_hours=-12)

    def test_invalid_batch_size_raises_error(
        self, reset_global_config: None
    ) -> None:
        """Test that invalid batch_size raises ValueError.

        Args:
            reset_global_config: Fixture to reset global config.
        """
        with pytest.raises(ValueError, match="cleanup_batch_size must be positive"):
            AICodeCleanupConfig(cleanup_batch_size=0)

        with pytest.raises(ValueError, match="cleanup_batch_size must be positive"):
            AICodeCleanupConfig(cleanup_batch_size=-100)

    def test_none_status_filter_defaults_to_fully_matched(
        self, reset_global_config: None
    ) -> None:
        """Test that None status_filter defaults to ['fully_matched'].

        Args:
            reset_global_config: Fixture to reset global config.
        """
        config = AICodeCleanupConfig(cleanup_status_filter=None)

        assert config.cleanup_status_filter == ["fully_matched"]

    def test_empty_status_filter_allowed(self, reset_global_config: None) -> None:
        """Test that empty status_filter list is allowed.

        Args:
            reset_global_config: Fixture to reset global config.
        """
        config = AICodeCleanupConfig(cleanup_status_filter=[])

        assert config.cleanup_status_filter == []


# =============================================================================
# get_cleanup_config Tests
# =============================================================================


class TestGetCleanupConfig:
    """Test cases for get_cleanup_config function."""

    def test_get_default_config(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test getting default configuration.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        config = get_cleanup_config()

        assert isinstance(config, AICodeCleanupConfig)
        assert config.cleanup_retention_days == 60
        assert config.cleanup_interval_hours == 24
        assert config.cleanup_cron == "0 3 * * *"
        assert config.cleanup_batch_size == 1000
        assert config.cleanup_dry_run is False

    def test_singleton_behavior(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test that get_cleanup_config returns singleton instance.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        config1 = get_cleanup_config()
        config2 = get_cleanup_config()

        assert config1 is config2

    def test_environment_variable_retention_days(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test environment variable override for retention_days.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        os.environ["AI_CLEANUP_RETENTION_DAYS"] = "90"

        config = get_cleanup_config()

        assert config.cleanup_retention_days == 90

    def test_environment_variable_interval_hours(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test environment variable override for interval_hours.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        os.environ["AI_CLEANUP_INTERVAL_HOURS"] = "12"

        config = get_cleanup_config()

        assert config.cleanup_interval_hours == 12

    def test_environment_variable_cron(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test environment variable override for cron expression.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        os.environ["AI_CLEANUP_CRON"] = "0 1 * * *"

        config = get_cleanup_config()

        assert config.cleanup_cron == "0 1 * * *"

    def test_environment_variable_batch_size(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test environment variable override for batch_size.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        os.environ["AI_CLEANUP_BATCH_SIZE"] = "500"

        config = get_cleanup_config()

        assert config.cleanup_batch_size == 500

    def test_environment_variable_dry_run_true(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test environment variable override for dry_run (true).

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        os.environ["AI_CLEANUP_DRY_RUN"] = "true"

        config = get_cleanup_config()

        assert config.cleanup_dry_run is True

    def test_environment_variable_dry_run_false(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test environment variable override for dry_run (false).

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        os.environ["AI_CLEANUP_DRY_RUN"] = "false"

        config = get_cleanup_config()

        assert config.cleanup_dry_run is False

    def test_environment_variable_dry_run_case_insensitive(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test environment variable dry_run is case-insensitive.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        os.environ["AI_CLEANUP_DRY_RUN"] = "TRUE"

        config = get_cleanup_config()

        assert config.cleanup_dry_run is True

    def test_environment_variable_invalid_value(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test that invalid environment variable value is handled.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        os.environ["AI_CLEANUP_DRY_RUN"] = "not_a_boolean"

        # Should not raise, just not match "true"
        config = get_cleanup_config()

        assert config.cleanup_dry_run is False

    def test_parameter_override_retention_days(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test parameter override for retention_days.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        config = get_cleanup_config(retention_days=120)

        assert config.cleanup_retention_days == 120

    def test_parameter_override_interval_hours(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test parameter override for interval_hours.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        config = get_cleanup_config(interval_hours=6)

        assert config.cleanup_interval_hours == 6

    def test_parameter_override_cron(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test parameter override for cron.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        config = get_cleanup_config(cron="*/30 * * * *")

        assert config.cleanup_cron == "*/30 * * * *"

    def test_parameter_override_batch_size(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test parameter override for batch_size.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        config = get_cleanup_config(batch_size=2000)

        assert config.cleanup_batch_size == 2000

    def test_parameter_override_dry_run(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test parameter override for dry_run.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        config = get_cleanup_config(dry_run=True)

        assert config.cleanup_dry_run is True

    def test_parameter_override_status_filter(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test parameter override for status_filter.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        status_filter = ["pending", "partially_matched", "fully_matched"]
        config = get_cleanup_config(status_filter=status_filter)

        assert config.cleanup_status_filter == status_filter

    def test_multiple_parameter_overrides(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test multiple parameter overrides.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        config = get_cleanup_config(
            retention_days=45,
            batch_size=2000,
            dry_run=True,
            status_filter=["pending"],
        )

        assert config.cleanup_retention_days == 45
        assert config.cleanup_batch_size == 2000
        assert config.cleanup_dry_run is True
        assert config.cleanup_status_filter == ["pending"]

    def test_environment_and_parameter_override(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test that parameter override takes precedence over environment.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        os.environ["AI_CLEANUP_RETENTION_DAYS"] = "30"

        # Parameter override should take precedence
        config = get_cleanup_config(retention_days=100)

        assert config.cleanup_retention_days == 100

    def test_global_config_persistence(
        self, reset_global_config: None, clear_env_vars: None
    ) -> None:
        """Test that global config persists across calls.

        Args:
            reset_global_config: Fixture to reset global config.
            clear_env_vars: Fixture to clear environment variables.
        """
        config1 = get_cleanup_config(retention_days=80)
        config2 = get_cleanup_config()

        # Should return the same instance with modified value
        assert config1 is config2
        assert config2.cleanup_retention_days == 80
