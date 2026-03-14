from __future__ import annotations

import httpx

from git_webhook_gateway.app.schemas import CommitEventBatch


class DownstreamClient:
    """下游 commit ingest HTTP 客户端。"""

    def __init__(self, base_url: str, ingest_path: str, auth_token: str | None, timeout_seconds: float) -> None:
        """初始化下游客户端。"""
        self._base_url = base_url.rstrip("/")
        self._ingest_path = ingest_path
        self._auth_token = auth_token
        self._timeout_seconds = timeout_seconds

    def send(self, batch: CommitEventBatch) -> dict[str, object]:
        """批量发送标准提交事件。"""
        headers = {"Content-Type": "application/json"}
        if self._auth_token:
            headers["Authorization"] = f"Bearer {self._auth_token}"
        with httpx.Client(timeout=self._timeout_seconds) as client:
            response = client.post(f"{self._base_url}{self._ingest_path}", json=batch.model_dump(mode='json'), headers=headers)
            response.raise_for_status()
            return response.json()
