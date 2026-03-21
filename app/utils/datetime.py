from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import get_settings


def normalize_datetime(value: datetime | None) -> datetime | None:
    """将时间统一转换为无时区的 UTC 时间，便于入库与比较。"""
    if value is None:
        return None

    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        return value.replace(tzinfo=None)

    return value.astimezone(timezone.utc).replace(tzinfo=None)


def to_app_timezone(value: datetime | None) -> datetime | None:
    """将库中的时间转换为应用配置时区，供接口出参展示。"""
    if value is None:
        return None

    app_timezone = ZoneInfo(get_settings().app.timezone)
    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        return value.replace(tzinfo=timezone.utc).astimezone(app_timezone)

    return value.astimezone(app_timezone)
