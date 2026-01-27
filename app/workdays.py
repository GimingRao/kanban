from __future__ import annotations

from datetime import date, timedelta

from chinese_calendar import is_workday


def is_work_day(day: date) -> bool:
    return is_workday(day)


def count_workdays(year: int, month: int) -> int:
    day = date(year, month, 1)
    count = 0
    while day.month == month:
        if is_work_day(day):
            count += 1
        day = day + timedelta(days=1)
    return count
