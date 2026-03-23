from __future__ import annotations

from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen
import json

from git_webhook_gateway.app.core.config import MainServiceSettings


class MainServiceError(RuntimeError):
    """表示主服务批量查重接口不可用。"""


class MainServiceClient:
    """调用主服务的 exists 接口做批量查重。"""

    def __init__(self, settings: MainServiceSettings) -> None:
        """初始化主服务查询客户端。"""
        self._settings = settings

    def check_existing_commit_urls(self, commit_urls: list[str]) -> set[str]:
        """批量查询已存在的 commit_url，并返回命中的集合。"""
        normalized_urls = [item.strip() for item in commit_urls if item and item.strip()]
        if not normalized_urls:
            return set()
        if not self._settings.base_url.strip():
            return set()

        payload = json.dumps({"commit_urls": normalized_urls}, ensure_ascii=False).encode("utf-8")
        request = Request(
            urljoin(self._settings.base_url.rstrip("/") + "/", self._settings.exists_path.lstrip("/")),
            data=payload,
            headers=self._build_headers(),
            method="POST",
        )
        try:
            with urlopen(request, timeout=self._settings.timeout_seconds) as response:
                raw_body = response.read().decode("utf-8")
        except (HTTPError, URLError, TimeoutError) as exc:
            raise MainServiceError("main service exists api is unavailable") from exc

        try:
            body = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise MainServiceError("main service exists api returned invalid json") from exc

        existing_commit_urls = body.get("existing_commit_urls")
        if not isinstance(existing_commit_urls, list):
            raise MainServiceError("main service exists api returned invalid payload")
        return {str(item).strip() for item in existing_commit_urls if str(item).strip()}

    def _build_headers(self) -> dict[str, str]:
        """构造主服务 exists 请求头。"""
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        }
        auth_token = self._settings.auth_token.strip()
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
        return headers
