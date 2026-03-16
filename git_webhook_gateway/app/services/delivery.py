from __future__ import annotations

import httpx

from git_webhook_gateway.app.schemas import CommitEventBatch


class DownstreamClient:
    """下游主服务 HTTP 客户端。"""

    def __init__(
        self,
        base_url: str,
        ingest_path: str,
        exists_path: str,
        auth_token: str | None,
        timeout_seconds: float,
    ) -> None:
        """初始化下游客户端。"""
        self._base_url = base_url.rstrip("/")
        self._ingest_path = ingest_path
        self._exists_path = exists_path
        self._auth_token = auth_token
        self._timeout_seconds = timeout_seconds

    def _build_headers(self) -> dict[str, str]:
        """构建请求头，复用认证配置。"""
        headers = {"Content-Type": "application/json"}
        if self._auth_token:
            headers["Authorization"] = f"Bearer {self._auth_token}"
        return headers

    def send(self, batch: CommitEventBatch) -> dict[str, object]:
        """批量发送标准提交事件。"""
        with httpx.Client(timeout=self._timeout_seconds) as client:
            response = client.post(
                f"{self._base_url}{self._ingest_path}",
                json=batch.model_dump(mode="json"),
                headers=self._build_headers(),
            )
            response.raise_for_status()
            return response.json()

    def get_existing_commit_urls(self, commit_urls: list[str]) -> set[str]:
        """批量查询主服务中已存在的 commit_url。"""
        if not commit_urls:
            return set()
        with httpx.Client(timeout=self._timeout_seconds) as client:
            response = client.post(
                f"{self._base_url}{self._exists_path}",
                json={"commit_urls": commit_urls},
                headers=self._build_headers(),
            )
            response.raise_for_status()
            data = response.json()
        return {
            str(item).strip()
            for item in data.get("existing_commit_urls", [])
            if item and str(item).strip()
        }
