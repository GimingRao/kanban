"""Common validation helper functions for API routes."""

from __future__ import annotations

from datetime import date

from fastapi import HTTPException


def validate_sort_field(sort: str, valid_fields: set[str]) -> None:
    """Validate that sort field is in the set of valid fields.

    Args:
        sort: The sort field value to validate
        valid_fields: Set of valid sort field values

    Raises:
        HTTPException: If sort is not in valid_fields (status 400)
    """
    if sort not in valid_fields:
        raise HTTPException(
            status_code=400,
            detail=f"sort must be one of: {', '.join(sorted(valid_fields))}",
        )


def validate_year_month(year: int, month: int) -> None:
    """Validate year and month parameters.

    Args:
        year: Year to validate (should be between 2020 and 2100)
        month: Month to validate (should be between 1 and 12)

    Raises:
        HTTPException: If year or month is invalid (status 400)
    """
    if not (2020 <= year <= 2100):
        raise HTTPException(
            status_code=400,
            detail=f"year must be between 2020 and 2100, got {year}",
        )
    if not (1 <= month <= 12):
        raise HTTPException(
            status_code=400,
            detail=f"month must be between 1 and 12, got {month}",
        )


def validate_date_range(
    start_year: int, start_month: int, end_year: int, end_month: int
) -> None:
    """Validate date range parameters.

    Ensures months are in valid range (1-12), years are reasonable,
    and that the end date is not before the start date.

    Args:
        start_year: Start year (should be between 2020 and 2100)
        start_month: Start month (should be between 1 and 12)
        end_year: End year (should be between 2020 and 2100)
        end_month: End month (should be between 1 and 12)

    Raises:
        HTTPException: If date range is invalid (status 400)
    """
    # Validate individual year/month values
    validate_year_month(start_year, start_month)
    validate_year_month(end_year, end_month)

    # Validate end date is not before start date
    if (start_year, start_month) > (end_year, end_month):
        raise HTTPException(
            status_code=400,
            detail=f"Start date ({start_year}-{start_month}) must be before or equal to end date ({end_year}-{end_month})",
        )


def validate_real_date_range(start_date: date, end_date: date) -> None:
    """验证真实日期区间是否合法。"""
    # 结束日期不能晚于今天，且开始日期不能晚于结束日期。
    today = date.today()
    if start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail=f"start_date ({start_date.isoformat()}) must be before or equal to end_date ({end_date.isoformat()})",
        )
    if end_date > today:
        raise HTTPException(
            status_code=400,
            detail=f"end_date ({end_date.isoformat()}) cannot be later than today ({today.isoformat()})",
        )
