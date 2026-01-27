from datetime import date

from app.utils.workdays import count_workdays, is_work_day


def test_is_work_day_returns_bool():
    assert isinstance(is_work_day(date(2025, 1, 1)), bool)


def test_count_workdays_positive():
    assert count_workdays(2025, 1) >= 0
