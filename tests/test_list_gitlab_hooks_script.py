from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

from git_webhook_gateway.app.core.config import RepoSettings

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "list_gitlab_hooks.py"
SPEC = importlib.util.spec_from_file_location("list_gitlab_hooks", SCRIPT_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class _FakeGitLabService:
    """模拟脚本依赖的 GitLabService。"""

    def __init__(
        self,
        repo_web_url: str,
        token: str,
        *,
        update_persists: bool = True,
        create_persists: bool = True,
    ) -> None:
        self.repo_web_url = repo_web_url
        self.token = token
        self.update_persists = update_persists
        self.create_persists = create_persists
        self.updated_calls: list[dict[str, object]] = []
        self.created_calls: list[dict[str, object]] = []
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
        payload = {
            "hook_id": hook_id,
            "url": url,
            "push_events": push_events,
            "tag_push_events": tag_push_events,
            "merge_requests_events": merge_requests_events,
            "enable_ssl_verification": enable_ssl_verification,
            "token": token,
        }
        self.updated_calls.append(payload)
        for index, hook in enumerate(self._hooks):
            if hook.get("id") != hook_id:
                continue
            if self.update_persists:
                updated_hook = dict(hook)
                updated_hook["url"] = url
                updated_hook["push_events"] = push_events
                updated_hook["tag_push_events"] = tag_push_events
                updated_hook["merge_requests_events"] = merge_requests_events
                updated_hook["enable_ssl_verification"] = enable_ssl_verification
                self._hooks[index] = updated_hook
                return updated_hook
            return dict(hook)
        return payload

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
        payload = {
            "url": url,
            "push_events": push_events,
            "tag_push_events": tag_push_events,
            "merge_requests_events": merge_requests_events,
            "enable_ssl_verification": enable_ssl_verification,
            "token": token,
        }
        self.created_calls.append(payload)
        if not self.create_persists:
            return {"url": "", "push_events": push_events}
        created_hook = {
            "id": max((int(item.get("id", 0)) for item in self._hooks), default=0) + 1,
            "url": url,
            "push_events": push_events,
            "tag_push_events": tag_push_events,
            "merge_requests_events": merge_requests_events,
            "enable_ssl_verification": enable_ssl_verification,
        }
        self._hooks.append(created_hook)
        return created_hook


class _FakeServiceFactory:
    def __init__(
        self,
        hooks: list[dict[str, object]] | None = None,
        *,
        update_persists: bool = True,
        create_persists: bool = True,
    ) -> None:
        self.hooks = hooks or []
        self.update_persists = update_persists
        self.create_persists = create_persists
        self.instances: list[_FakeGitLabService] = []
        self._shared_hooks = [dict(item) for item in self.hooks]

    def __call__(self, repo_web_url: str, token: str) -> _FakeGitLabService:
        service = _FakeGitLabService(
            repo_web_url,
            token,
            update_persists=self.update_persists,
            create_persists=self.create_persists,
        )
        service._hooks = self._shared_hooks
        self.instances.append(service)
        return service


def test_find_repo_settings_by_key_matches_configured_repo(monkeypatch) -> None:
    """验证脚本支持通过 repo.key 命中 gateway 仓库配置。"""

    class _Settings:
        repos = [
            RepoSettings(
                key="group/project",
                web_url="https://gitlab.example.com/group/project",
                token="config-token",
            )
        ]
        gitlab = type("GitlabConfig", (), {"webhook_token": "hook-secret"})()

    monkeypatch.setattr(MODULE, "load_settings", lambda config_path=None: _Settings())

    repo = MODULE.find_repo_settings_by_key("group/project", config_path=None)

    assert repo is not None
    assert repo.key == "group/project"
    assert repo.token == "config-token"


def test_find_repo_settings_by_url_supports_pattern_fallback(monkeypatch) -> None:
    """验证脚本在 URL 精确未命中时会回退到 web_url_pattern。"""

    class _Settings:
        repos = [
            RepoSettings(
                key="template/project",
                web_url="https://gitlab.example.com/template/project",
                web_url_pattern=r"https://gitlab\.example\.com/group/.+",
                token="config-token",
            )
        ]
        gitlab = type("GitlabConfig", (), {"webhook_token": "hook-secret"})()

    monkeypatch.setattr(MODULE, "load_settings", lambda config_path=None: _Settings())

    repo = MODULE.find_repo_settings_by_url("https://gitlab.example.com/group/project", config_path=None)

    assert repo is not None
    assert repo.repo_key == "group/project"
    assert repo.repo_url == "https://gitlab.example.com/group/project"
    assert repo.settings.token == "config-token"


def test_resolve_runtime_options_uses_repo_key_config_and_webhook_token(monkeypatch) -> None:
    """验证 repo.key 输入时会复用配置中的仓库 URL、token 和 webhook token。"""

    class _Settings:
        repos = [
            RepoSettings(
                key="group/project",
                web_url="https://gitlab.example.com/group/project",
                token="config-token",
            )
        ]
        gitlab = type("GitlabConfig", (), {"webhook_token": "hook-secret"})()

    monkeypatch.setattr(MODULE, "load_settings", lambda config_path=None: _Settings())

    options = MODULE.resolve_runtime_options(repo="group/project", token=None, config_path=None)

    assert options.input_value == "group/project"
    assert options.repo_key == "group/project"
    assert options.repo_url == "https://gitlab.example.com/group/project"
    assert options.token == "config-token"
    assert options.webhook_token == "hook-secret"


def test_resolve_runtime_options_explicit_token_overrides_config(monkeypatch) -> None:
    """验证显式传入的 token 优先级高于配置。"""

    class _Settings:
        repos = [
            RepoSettings(
                key="group/project",
                web_url="https://gitlab.example.com/group/project",
                token="config-token",
            )
        ]
        gitlab = type("GitlabConfig", (), {"webhook_token": "hook-secret"})()

    monkeypatch.setattr(MODULE, "load_settings", lambda config_path=None: _Settings())

    options = MODULE.resolve_runtime_options(
        repo="https://gitlab.example.com/group/project",
        token="explicit-token",
        config_path=None,
    )

    assert options.repo_key == "group/project"
    assert options.token == "explicit-token"


def test_classify_hooks_old_only() -> None:
    hooks = [{"id": 12, "url": MODULE.OLD_HOOK_URL}]

    result = MODULE.classify_hooks(hooks)

    assert result.status == "old_hook_exists"
    assert result.action == "prompt_replace"
    assert result.old_hooks == hooks
    assert result.new_hooks == []


def test_classify_hooks_new_only() -> None:
    hooks = [{"id": 13, "url": MODULE.NEW_HOOK_URL}]

    result = MODULE.classify_hooks(hooks)

    assert result.status == "new_hook_exists"
    assert result.action == "noop"


def test_classify_hooks_both_exist() -> None:
    hooks = [
        {"id": 12, "url": MODULE.OLD_HOOK_URL},
        {"id": 13, "url": MODULE.NEW_HOOK_URL},
    ]

    result = MODULE.classify_hooks(hooks)

    assert result.status == "both_exist"
    assert result.action == "noop"


def test_classify_hooks_none_match() -> None:
    result = MODULE.classify_hooks([{"id": 99, "url": "https://example.com/other"}])

    assert result.status == "no_matching_hook"
    assert result.action == "prompt_create"


def test_apply_action_updates_old_hook_after_confirmation() -> None:
    factory = _FakeServiceFactory([{"id": 12, "url": MODULE.OLD_HOOK_URL}])
    options = MODULE.RuntimeOptions(
        input_value="group/project",
        repo_key="group/project",
        repo_url="https://gitlab.example.com/group/project",
        token="gitlab-token",
        webhook_token="hook-secret",
    )
    classification = MODULE.classify_hooks([{"id": 12, "url": MODULE.OLD_HOOK_URL}])

    result = MODULE.apply_action(
        options=options,
        classification=classification,
        gitlab_service_factory=factory,
        input_func=lambda prompt: "y",
    )

    assert result.changed is True
    assert factory.instances[0].updated_calls == [
        {
            "hook_id": 12,
            "url": MODULE.NEW_HOOK_URL,
            "push_events": True,
            "tag_push_events": False,
            "merge_requests_events": False,
            "enable_ssl_verification": False,
            "token": "hook-secret",
        }
    ]
    assert factory.instances[0].created_calls == []
    assert factory.instances[0].list_project_hooks() == [
        {
            "id": 12,
            "url": MODULE.NEW_HOOK_URL,
            "push_events": True,
            "tag_push_events": False,
            "merge_requests_events": False,
            "enable_ssl_verification": False,
        }
    ]


def test_apply_action_reports_failure_when_update_does_not_persist() -> None:
    factory = _FakeServiceFactory([{"id": 12, "url": MODULE.OLD_HOOK_URL}], update_persists=False)
    options = MODULE.RuntimeOptions(
        input_value="group/project",
        repo_key="group/project",
        repo_url="https://gitlab.example.com/group/project",
        token="gitlab-token",
        webhook_token="hook-secret",
    )
    classification = MODULE.classify_hooks([{"id": 12, "url": MODULE.OLD_HOOK_URL}])

    result = MODULE.apply_action(
        options=options,
        classification=classification,
        gitlab_service_factory=factory,
        input_func=lambda prompt: "y",
    )

    assert result.changed is False
    assert result.message == "GitLab hook 更新未生效，请检查仓库 hook 状态"
    assert factory.instances[0].list_project_hooks() == [{"id": 12, "url": MODULE.OLD_HOOK_URL}]


def test_apply_action_decline_update_keeps_hooks_unchanged() -> None:
    factory = _FakeServiceFactory([{"id": 12, "url": MODULE.OLD_HOOK_URL}])
    options = MODULE.RuntimeOptions(
        input_value="group/project",
        repo_key="group/project",
        repo_url="https://gitlab.example.com/group/project",
        token="gitlab-token",
        webhook_token="hook-secret",
    )
    classification = MODULE.classify_hooks([{"id": 12, "url": MODULE.OLD_HOOK_URL}])

    result = MODULE.apply_action(
        options=options,
        classification=classification,
        gitlab_service_factory=factory,
        input_func=lambda prompt: "n",
    )

    assert result.changed is False
    assert factory.instances[0].updated_calls == []
    assert factory.instances[0].created_calls == []


def test_apply_action_creates_new_hook_after_confirmation() -> None:
    factory = _FakeServiceFactory([])
    options = MODULE.RuntimeOptions(
        input_value="group/project",
        repo_key="group/project",
        repo_url="https://gitlab.example.com/group/project",
        token="gitlab-token",
        webhook_token="hook-secret",
    )
    classification = MODULE.classify_hooks([])

    result = MODULE.apply_action(
        options=options,
        classification=classification,
        gitlab_service_factory=factory,
        input_func=lambda prompt: "yes",
    )

    assert result.changed is True
    assert factory.instances[0].created_calls == [
        {
            "url": MODULE.NEW_HOOK_URL,
            "push_events": True,
            "tag_push_events": False,
            "merge_requests_events": False,
            "enable_ssl_verification": False,
            "token": "hook-secret",
        }
    ]
    assert factory.instances[0].updated_calls == []
    assert factory.instances[0].list_project_hooks() == [
        {
            "id": 1,
            "url": MODULE.NEW_HOOK_URL,
            "push_events": True,
            "tag_push_events": False,
            "merge_requests_events": False,
            "enable_ssl_verification": False,
        }
    ]


def test_apply_action_reports_failure_when_create_does_not_persist() -> None:
    factory = _FakeServiceFactory([], create_persists=False)
    options = MODULE.RuntimeOptions(
        input_value="group/project",
        repo_key="group/project",
        repo_url="https://gitlab.example.com/group/project",
        token="gitlab-token",
        webhook_token="hook-secret",
    )
    classification = MODULE.classify_hooks([])

    result = MODULE.apply_action(
        options=options,
        classification=classification,
        gitlab_service_factory=factory,
        input_func=lambda prompt: "yes",
    )

    assert result.changed is False
    assert result.message == "GitLab hook 新建未生效，请检查仓库 hook 状态"
    assert factory.instances[0].list_project_hooks() == []


def test_apply_action_decline_create_keeps_hooks_unchanged() -> None:
    factory = _FakeServiceFactory([])
    options = MODULE.RuntimeOptions(
        input_value="group/project",
        repo_key="group/project",
        repo_url="https://gitlab.example.com/group/project",
        token="gitlab-token",
        webhook_token="hook-secret",
    )
    classification = MODULE.classify_hooks([])

    result = MODULE.apply_action(
        options=options,
        classification=classification,
        gitlab_service_factory=factory,
        input_func=lambda prompt: "",
    )

    assert result.changed is False
    assert factory.instances[0].created_calls == []
    assert factory.instances[0].updated_calls == []


def test_build_output_payload_contains_status_and_message() -> None:
    options = MODULE.RuntimeOptions(
        input_value="group/project",
        repo_key="group/project",
        repo_url="https://gitlab.example.com/group/project",
        token="gitlab-token",
        webhook_token="hook-secret",
    )
    classification = MODULE.classify_hooks([])
    result = MODULE.ActionResult(
        status="no_matching_hook",
        action="prompt_create",
        changed=False,
        message="未执行修改",
    )

    payload = MODULE.build_output_payload(options, [], classification, result)

    assert payload["status"] == "no_matching_hook"
    assert payload["action"] == "prompt_create"
    assert payload["changed"] is False
    assert payload["message"] == "未执行修改"


def test_main_compact_output_uses_post_action_hooks(monkeypatch, capsys) -> None:
    factory = _FakeServiceFactory([{"id": 12, "url": MODULE.OLD_HOOK_URL}])
    options = MODULE.RuntimeOptions(
        input_value="group/project",
        repo_key="group/project",
        repo_url="https://gitlab.example.com/group/project",
        token="gitlab-token",
        webhook_token="hook-secret",
    )
    original_apply_action = MODULE.apply_action

    monkeypatch.setattr(
        MODULE,
        "parse_args",
        lambda: type("Args", (), {"repo": "group/project", "token": None, "config": None, "compact": True})(),
    )
    monkeypatch.setattr(MODULE, "resolve_runtime_options", lambda repo, token, config_path: options)
    monkeypatch.setattr(MODULE, "list_hooks", lambda *, repo_url, token, gitlab_service_factory=MODULE.GitLabService: factory(repo_url, token).list_project_hooks())
    monkeypatch.setattr(
        MODULE,
        "apply_action",
        lambda *, options, classification: original_apply_action(
            options=options,
            classification=classification,
            gitlab_service_factory=factory,
            input_func=lambda prompt: "y",
        ),
    )

    exit_code = MODULE.main()

    assert exit_code == 0
    output_lines = capsys.readouterr().out.strip().splitlines()
    payload = json.loads(output_lines[-1])
    assert payload["status"] == "new_hook_exists"
    assert payload["changed"] is True
    assert payload["new_hooks"] == [
        {
            "id": 12,
            "url": MODULE.NEW_HOOK_URL,
            "push_events": True,
            "tag_push_events": False,
            "merge_requests_events": False,
            "enable_ssl_verification": False,
        }
    ]
    assert payload["old_hooks"] == []


def test_script_bootstraps_repo_root_into_sys_path() -> None:
    assert str(MODULE.ROOT) == str(Path(__file__).resolve().parents[1])
    assert str(MODULE.ROOT) in sys.path
