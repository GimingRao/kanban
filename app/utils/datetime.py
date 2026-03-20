from __future__ import annotations

from datetime import datetime, timezone


def normalize_datetime(value: datetime | None) -> datetime | None:
    """将时间统一转换为无时区的 UTC 时间，便于入库与比较。"""
    if value is None:
        return None

    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        return value.replace(tzinfo=None)

    return value.astimezone(timezone.utc).replace(tzinfo=None)
