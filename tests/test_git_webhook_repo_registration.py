from __future__ import annotations

from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from git_webhook_gateway.app.core.config import GatewaySettings, GitLabSettings, RepoSettings, load_settings, save_settings, upsert_repo_settings
from git_webhook_gateway.app.main import create_app
from git_webhook_gateway.app.services.main_service_client import MainServiceError


class _FakeGitLabService:
    def __init__(self, repo_web_url: str, token: str) -> None:
        self.repo_web_url = repo_web_url
        self.token = token
        self._hooks: list[dict[str, object]] = []

    def list_project_hooks(self) -> list[dict[str, object]]:
        return [dict(item) for item in self._hooks]

    def update_project_hook(
        self,
        hook_id: int,
        *,
        url: str,
        push_events: bool = True,
        tag_push_events: bool = False,
        merge_requests_events: bool = False,
        enable_ssl_verification: bool = False,
        token: str = "",
    ) -> dict[str, object]:
        for index, hook in enumerate(self._hooks):
            if hook.get("id") != hook_id:
                continue
            updated = dict(hook)
            updated["url"] = url
            updated["push_events"] = push_events
            updated["tag_push_events"] = tag_push_events
            updated["merge_requests_events"] = merge_requests_events
            updated["enable_ssl_verification"] = enable_ssl_verification
            if token:
                updated["token"] = token
            self._hooks[index] = updated
            return updated
        raise AssertionError("hook not found")

    def create_project_hook(
        self,
        *,
        url: str,
        push_events: bool = True,
        tag_push_events: bool = False,
        merge_requests_events: bool = False,
        enable_ssl_verification: bool = False,
        token: str = "",
    ) -> dict[str, object]:
        created = {
            "id": len(self._hooks) + 1,
            "url": url,
            "push_events": push_events,
            "tag_push_events": tag_push_events,
            "merge_requests_events": merge_requests_events,
            "enable_ssl_verification": enable_ssl_verification,
        }
        if token:
            created["token"] = token
        self._hooks.append(created)
        return created


def test_upsert_repo_settings_creates_new_repo(tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(GatewaySettings(gitlab=GitLabSettings(webhook_token="hook-secret")), config_path=config_path)

    result = upsert_repo_settings(
        repo_url="https://gitlab.example.com/group/project.git",
        token="gitlab-token",
        config_path=config_path,
    )

    assert result.action == "created"
    assert result.path == config_path
    assert result.repo.key == "group/project"
    assert result.repo.web_url == "https://gitlab.example.com/group/project"
    reloaded = load_settings(config_path)
    assert len(reloaded.repos) == 1
    assert reloaded.repos[0].token == "gitlab-token"


def test_upsert_repo_settings_updates_existing_repo_token(tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(
        GatewaySettings(
            gitlab=GitLabSettings(webhook_token="hook-secret"),
            repos=[],
        ),
        config_path=config_path,
    )
    upsert_repo_settings(repo_url="https://gitlab.example.com/group/project", token="old-token", config_path=config_path)

    result = upsert_repo_settings(
        repo_url="https://gitlab.example.com/group/project.git",
        token="new-token",
        config_path=config_path,
    )

    assert result.action == "updated"
    reloaded = load_settings(config_path)
    assert len(reloaded.repos) == 1
    assert reloaded.repos[0].token == "new-token"
    assert reloaded.repos[0].web_url == "https://gitlab.example.com/group/project"


def test_register_repo_api_creates_config_and_hook(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(GatewaySettings(gitlab=GitLabSettings(webhook_token="hook-secret")), config_path=config_path)
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))
    monkeypatch.setattr("git_webhook_gateway.app.api.repo_registration.GitLabService", _FakeGitLabService)

    client = TestClient(create_app(load_settings(config_path)))
    response = client.post(
        "/api/repos/register",
        json={
            "repo_url": "https://gitlab.example.com/group/project.git",
            "token": "gitlab-token",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["repo_key"] == "group/project"
    assert payload["repo_url"] == "https://gitlab.example.com/group/project"
    assert payload["config_action"] == "created"
    assert payload["hook_status"] == "new_hook_exists"
    assert payload["hook_action"] == "created"
    assert payload["changed"] is True
    assert payload["message"] == "仓库注册成功"
    assert payload["steps"]["config"] == {
        "status": "success",
        "action": "created",
        "message": "配置写入成功",
    }
    assert payload["steps"]["webhook"]["status"] == "success"
    assert payload["steps"]["runtime_reload"] == {
        "status": "success",
        "action": "",
        "message": "运行时配置已刷新",
    }
    assert "https://gitlab.example.com/group/project" in client.app.state.repo_by_url

    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert raw["repos"][0]["key"] == "group/project"
    assert raw["repos"][0]["token"] == "gitlab-token"


def test_register_repo_api_updates_existing_repo(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(GatewaySettings(gitlab=GitLabSettings(webhook_token="hook-secret")), config_path=config_path)
    upsert_repo_settings(repo_url="https://gitlab.example.com/group/project", token="old-token", config_path=config_path)
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))
    monkeypatch.setattr("git_webhook_gateway.app.api.repo_registration.GitLabService", _FakeGitLabService)

    client = TestClient(create_app(load_settings(config_path)))
    response = client.post(
        "/api/repos/register",
        json={
            "repo_url": "https://gitlab.example.com/group/project",
            "token": "new-token",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["config_action"] == "updated"
    assert payload["steps"]["config"]["status"] == "success"
    assert payload["steps"]["webhook"]["status"] == "success"
    assert payload["steps"]["runtime_reload"]["status"] == "success"
    reloaded = load_settings(config_path)
    assert reloaded.repos[0].token == "new-token"
    assert client.app.state.gateway_settings.repos[0].token == "new-token"


def test_reload_repos_api_refreshes_runtime_state(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(GatewaySettings(gitlab=GitLabSettings(webhook_token="hook-secret")), config_path=config_path)
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))

    client = TestClient(create_app(load_settings(config_path)))
    upsert_repo_settings(
        repo_url="https://gitlab.example.com/group/project.git",
        token="gitlab-token",
        config_path=config_path,
    )

    response = client.post("/api/repos/reload")

    assert response.status_code == 200
    assert response.json() == {
        "status": "reloaded",
        "config_path": str(config_path),
        "repo_count": 1,
    }
    assert len(client.app.state.gateway_settings.repos) == 1
    assert "https://gitlab.example.com/group/project" in client.app.state.repo_by_url


def test_get_repo_ignore_returns_exact_match(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(
        GatewaySettings(
            gitlab=GitLabSettings(webhook_token="hook-secret"),
            repos=[
                RepoSettings(
                    key="group/project",
                    web_url="https://gitlab.example.com/group/project",
                    token="gitlab-token",
                    ignore=["generated/", "dist/"],
                )
            ],
        ),
        config_path=config_path,
    )
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))

    client = TestClient(create_app(load_settings(config_path)))
    response = client.get("/api/repos/ignore", params={"repo_url": "https://gitlab.example.com/group/project.git"})

    assert response.status_code == 200
    assert response.json() == {
        "repo_key": "group/project",
        "repo_url": "https://gitlab.example.com/group/project",
        "ignore": ["generated/", "dist/"],
    }


def test_get_repo_ignore_supports_regex_fallback(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(
        GatewaySettings(
            gitlab=GitLabSettings(webhook_token="hook-secret"),
            repos=[
                RepoSettings(
                    key="sandboxes/default",
                    web_url="https://gitlab.example.com/sandboxes/template",
                    web_url_pattern=r"https://gitlab\.example\.com/sandboxes/.+",
                    token="gitlab-token",
                    ignore=["build/"],
                )
            ],
        ),
        config_path=config_path,
    )
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))

    client = TestClient(create_app(load_settings(config_path)))
    response = client.get("/api/repos/ignore", params={"repo_url": "https://gitlab.example.com/sandboxes/demo.git"})

    assert response.status_code == 200
    assert response.json() == {
        "repo_key": "sandboxes/demo",
        "repo_url": "https://gitlab.example.com/sandboxes/demo",
        "ignore": ["build/"],
    }


def test_update_repo_ignore_persists_and_refreshes_runtime(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(
        GatewaySettings(
            gitlab=GitLabSettings(webhook_token="hook-secret"),
            repos=[
                RepoSettings(
                    key="group/project",
                    web_url="https://gitlab.example.com/group/project",
                    token="gitlab-token",
                    ignore=["generated/"],
                )
            ],
        ),
        config_path=config_path,
    )
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))

    client = TestClient(create_app(load_settings(config_path)))
    response = client.put(
        "/api/repos/ignore",
        json={
            "repo_url": "https://gitlab.example.com/group/project/",
            "ignore": ["generated/", "tmp/", "  ", "dist/"],
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "repo_key": "group/project",
        "repo_url": "https://gitlab.example.com/group/project",
        "ignore": ["generated/", "tmp/", "dist/"],
    }
    reloaded = load_settings(config_path)
    assert reloaded.repos[0].ignore == ["generated/", "tmp/", "dist/"]
    assert client.app.state.gateway_settings.repos[0].ignore == ["generated/", "tmp/", "dist/"]


def test_update_repo_ignore_uses_regex_matched_config(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(
        GatewaySettings(
            gitlab=GitLabSettings(webhook_token="hook-secret"),
            repos=[
                RepoSettings(
                    key="sandboxes/default",
                    web_url="https://gitlab.example.com/sandboxes/template",
                    web_url_pattern=r"https://gitlab\.example\.com/sandboxes/.+",
                    token="gitlab-token",
                    ignore=["build/"],
                )
            ],
        ),
        config_path=config_path,
    )
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))

    client = TestClient(create_app(load_settings(config_path)))
    response = client.put(
        "/api/repos/ignore",
        json={
            "repo_url": "https://gitlab.example.com/sandboxes/demo",
            "ignore": ["build/", "vendor/"],
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "repo_key": "sandboxes/demo",
        "repo_url": "https://gitlab.example.com/sandboxes/demo",
        "ignore": ["build/", "vendor/"],
    }
    reloaded = load_settings(config_path)
    assert reloaded.repos[0].ignore == ["build/", "vendor/"]


def test_reload_repos_api_keeps_old_runtime_state_when_load_fails(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(GatewaySettings(gitlab=GitLabSettings(webhook_token="hook-secret")), config_path=config_path)
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))

    client = TestClient(create_app(load_settings(config_path)))
    original_settings = client.app.state.gateway_settings
    original_repo_by_url = dict(client.app.state.repo_by_url)

    def _raise_main_service_error(_config_path=None):
        raise MainServiceError("boom")

    monkeypatch.setattr("git_webhook_gateway.app.api.repo_registration.load_settings", _raise_main_service_error)

    response = client.post("/api/repos/reload")

    assert response.status_code == 500
    assert "Failed to reload repo config" in response.json()["detail"]
    assert client.app.state.gateway_settings is original_settings
    assert client.app.state.repo_by_url == original_repo_by_url


def test_register_repo_api_rejects_invalid_repo_url(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(GatewaySettings(gitlab=GitLabSettings(webhook_token="hook-secret")), config_path=config_path)
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))

    client = TestClient(create_app(load_settings(config_path)))
    response = client.post(
        "/api/repos/register",
        json={
            "repo_url": " ",
            "token": "gitlab-token",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid repo_url"


def test_register_repo_api_returns_partial_failure_when_gitlab_fails(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(GatewaySettings(gitlab=GitLabSettings(webhook_token="hook-secret")), config_path=config_path)
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))

    class _FailingGitLabService:
        def __init__(self, repo_web_url: str, token: str) -> None:
            raise RuntimeError(f"failed to access {repo_web_url} with {token}")

    monkeypatch.setattr("git_webhook_gateway.app.api.repo_registration.GitLabService", _FailingGitLabService)

    client = TestClient(create_app(load_settings(config_path)))
    response = client.post(
        "/api/repos/register",
        json={
            "repo_url": "https://gitlab.example.com/group/project",
            "token": "gitlab-token",
        },
    )

    assert response.status_code == 207
    payload = response.json()
    assert payload["message"] == "仓库与运行时已处理，但 WebHook 创建失败"
    assert payload["steps"]["config"] == {
        "status": "success",
        "action": "created",
        "message": "配置写入成功",
    }
    assert payload["steps"]["runtime_reload"] == {
        "status": "success",
        "action": "",
        "message": "运行时配置已刷新",
    }
    assert payload["steps"]["webhook"]["status"] == "failed"
    assert "WebHook 写入失败" in payload["steps"]["webhook"]["message"]


def test_register_repo_api_returns_partial_failure_when_runtime_reload_fails(monkeypatch, tmp_path) -> None:
    config_path = tmp_path / "settings.yaml"
    save_settings(GatewaySettings(gitlab=GitLabSettings(webhook_token="hook-secret")), config_path=config_path)
    monkeypatch.setenv("GATEWAY_CONFIG_PATH", str(config_path))
    monkeypatch.setattr("git_webhook_gateway.app.api.repo_registration.GitLabService", _FakeGitLabService)

    def _raise_runtime_error(app, settings) -> None:
        raise RuntimeError("reload boom")

    monkeypatch.setattr("git_webhook_gateway.app.api.repo_registration.replace_runtime_settings", _raise_runtime_error)

    client = TestClient(create_app(load_settings(config_path)))
    response = client.post(
        "/api/repos/register",
        json={
            "repo_url": "https://gitlab.example.com/group/project",
            "token": "gitlab-token",
        },
    )

    assert response.status_code == 207
    payload = response.json()
    assert payload["message"] == "仓库已写入配置，但运行时刷新失败"
    assert payload["steps"]["config"]["status"] == "success"
    assert payload["steps"]["runtime_reload"]["status"] == "failed"
    assert "运行时刷新失败" in payload["steps"]["runtime_reload"]["message"]
    assert payload["steps"]["webhook"] == {
        "status": "skipped",
        "action": "",
        "message": "",
    }
    reloaded = load_settings(config_path)
    assert len(reloaded.repos) == 1
    assert reloaded.repos[0].token == "gitlab-token"
