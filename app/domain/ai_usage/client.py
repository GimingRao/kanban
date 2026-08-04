from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.core.config import get_settings

TRACE_PAGE_SIZE = 100
TRACE_REQUEST_TIMEOUT = 10


class LangfuseUnavailableError(RuntimeError):
    """Langfuse 服务未配置或不可用（连接失败/超时/鉴权失败/非 2xx）时抛出。"""


class LangfuseClient:
    """Langfuse 公开 API 客户端。"""

    def __init__(self, base_url: str, api_key: str) -> None:
        self.base_url = (base_url or "").strip()
        self.api_key = api_key or ""
        if not self.base_url:
            raise LangfuseUnavailableError("langfuse 未配置 base_url")

        # api_key 形如 "pk-xxx:sk-xxx"，直接按冒号拆分出 Basic Auth 的用户名与密码。
        if ":" in self.api_key:
            public_key, secret_key = self.api_key.split(":", 1)
        else:
            public_key, secret_key = self.api_key, ""

        self._client = httpx.Client(
            base_url=self.base_url,
            auth=(public_key, secret_key),
            timeout=TRACE_REQUEST_TIMEOUT,
        )

    def fetch_user_traces(self, user_id: str, start_date: date, end_date: date) -> list[dict[str, Any]]:
        """按时间范围分页拉取指定用户的全量 traces。"""
        start_at = self._to_api_timestamp(start_date)
        # 结束时间取 end_date 次日零点，保证结束日期当天数据完整。
        end_at = self._to_api_timestamp(end_date + timedelta(days=1))

        traces: list[dict[str, Any]] = []
        page = 1
        while True:
            payload = self._request_page(user_id=user_id, start_at=start_at, end_at=end_at, page=page)
            data = payload.get("data") or []
            for item in data:
                traces.append(
                    {
                        "timestamp": item.get("timestamp"),
                        "sessionId": item.get("sessionId"),
                        "tags": item.get("tags") or [],
                        "input": item.get("input"),
                        "output": item.get("output"),
                        "metadata": item.get("metadata") or {},
                    }
                )

            total_items = (payload.get("meta") or {}).get("totalItems") or 0
            if page * TRACE_PAGE_SIZE >= total_items or len(data) < TRACE_PAGE_SIZE:
                break
            page += 1

        return traces

    def close(self) -> None:
        """关闭底层 HTTP 连接。"""
        self._client.close()

    def _to_api_timestamp(self, value: date) -> str:
        """将本地日期转换为带时区的 ISO8601 时间戳（如 2026-07-06T00:00:00+08:00）。"""
        app_timezone = ZoneInfo(get_settings().app.timezone)
        return datetime.combine(value, time.min).replace(tzinfo=app_timezone).isoformat()

    def _request_page(
        self,
        *,
        user_id: str,
        start_at: str,
        end_at: str,
        page: int,
    ) -> dict[str, Any]:
        try:
            response = self._client.get(
                "/api/public/traces",
                params={
                    "userId": user_id,
                    "fromTimestamp": start_at,
                    "toTimestamp": end_at,
                    "limit": TRACE_PAGE_SIZE,
                    "page": page,
                },
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise LangfuseUnavailableError(f"langfuse 请求失败: {exc}") from exc
