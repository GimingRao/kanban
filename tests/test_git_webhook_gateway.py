from __future__ import annotations

import json
from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.utils import Normalizer
from git_webhook_gateway.app.api.webhooks import build_router
from git_webhook_gateway.app.core.config import GatewaySettings, GitLabSettings, KafkaSettings, LoggingSettings, RepoSettings
from git_webhook_gateway.app.runtime import build_repo_index
from git_webhook_gateway.app.core import error_archive as gateway_error_archive
from git_webhook_gateway.app.schemas import GitLabPushContext
from git_webhook_gateway.app.services.delivery import KafkaEventProducer
from git_webhook_gateway.app.services.event_builder import (
    build_commit_events,
    build_commit_url,
    extract_push_context,
    filter_existing_commit_shas,
    resolve_commit_shas,
)
from git_webhook_gateway.app.services.path_filter import should_ignore_path
from git_webhook_gateway.app.services.main_service_client import MainServiceError


class _FakeCommit:
    def __init__(self, message: str = "feat: add api") -> None:
        self.message = message
        self.author_name = "Alice"
        self.author_email = "alice@example.com"
        self.committed_date = "2026-03-12T10:00:00+08:00"
        self.web_url = "https://gitlab.example.com/group/project/-/commit/abc123"
        self.parent_ids = ["parent-1"]


class _FakeMergeCommit(_FakeCommit):
    def __init__(self) -> None:
        super().__init__()
        self.parent_ids = ["parent-1", "parent-2"]


class _FakeGitLabService:
    def resolve_project_name(self) -> str:
        """返回当前测试仓库的项目名。"""
        return "group/project"

    def get_commit(self, commit_sha: str) -> _FakeCommit:
        assert commit_sha == "abc123"
        return _FakeCommit()

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, object]]:
        assert commit_sha == "abc123"
        return [
            {
                "old_path": "app/main.py",
                "new_path": "app/main.py",
                "diff": "@@ -1 +1 @@\n-print(1)\n+print(2)",
            }
        ]


class _FakeGitLabServiceWithEmptyDiff:
    def resolve_project_name(self) -> str:
        """返回当前测试仓库的项目名。"""
        return "group/project"

    def get_commit(self, commit_sha: str) -> _FakeCommit:
        assert commit_sha == "abc123"
        return _FakeCommit()

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, object]]:
        assert commit_sha == "abc123"
        return []


class _FakeGitLabServiceWithMergeCommit:
    def resolve_project_name(self) -> str:
        """返回当前测试仓库的项目名。"""
        return "group/project"

    def get_commit(self, commit_sha: str) -> _FakeMergeCommit:
        assert commit_sha == "abc123"
        return _FakeMergeCommit()

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, object]]:
        raise AssertionError("merge commit should be skipped before diff is fetched")


class _FakeGitLabServiceWithFilteredMessage:
    def __init__(self, message: str) -> None:
        self.message = message

    def resolve_project_name(self) -> str:
        """返回当前测试仓库的项目名。"""
        return "group/project"

    def get_commit(self, commit_sha: str) -> _FakeCommit:
        assert commit_sha == "abc123"
        return _FakeCommit(message=self.message)

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, object]]:
        raise AssertionError("filtered commit message should be skipped before diff is fetched")


class _FakeGitLabServiceWithMarkdownDiff:
    def resolve_project_name(self) -> str:
        """返回当前测试仓库的项目名。"""
        return "group/project"

    def get_commit(self, commit_sha: str) -> _FakeCommit:
        assert commit_sha == "abc123"
        return _FakeCommit()

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, object]]:
        assert commit_sha == "abc123"
        return [
            {
                "old_path": "docs/README.md",
                "new_path": "docs/README.md",
                "diff": "@@ -1 +1 @@\n-old\n+new",
            }
        ]


class _FakeGitLabServiceWithRepoIgnoredDiff:
    def resolve_project_name(self) -> str:
        """返回当前测试仓库的项目名。"""
        return "group/project"

    def get_commit(self, commit_sha: str) -> _FakeCommit:
        assert commit_sha == "abc123"
        return _FakeCommit()

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, object]]:
        assert commit_sha == "abc123"
        return [
            {
                "old_path": "generated/api/client.py",
                "new_path": "generated/api/client.py",
                "diff": "@@ -1 +1 @@\n-old\n+new",
            }
        ]


class _FakeCompareService:
    def __init__(self, compared: list[str]) -> None:
        self.compared = compared
        self.called = False

    def list_compare_commit_shas(self, before: str, after: str) -> list[str]:
        self.called = True
        return self.compared


def test_extract_push_context_builds_delivery_and_commit_shas() -> None:
    headers = {"X-Gitlab-Event": "Push Hook", "X-Gitlab-Event-UUID": "evt-1"}
    payload = {
        "project": {"web_url": "https://gitlab.example.com/group/project"},
        "ref": "refs/heads/main",
        "before": "old",
        "after": "new",
        "total_commits_count": 1,
        "commits": [{"id": "abc123"}],
    }

    context = extract_push_context(headers, payload)

    assert context.delivery_id == "evt-1"
    assert context.branch == "main"
    assert context.commit_shas == ["abc123"]


def test_build_commit_events_outputs_new_structure() -> None:
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabService(),
    )

    assert len(events) == 1
    event = events[0]
    assert event.event_id == "evt-1:1"
    assert event.repo.key == "group/demo"
    assert event.repo.project_name == "group/project"
    assert event.commit.url.endswith("/commit/abc123")
    assert event.author.email == "alice@example.com"
    assert event.commit.committed_at == datetime.fromisoformat("2026-03-12T10:00:00+08:00")
    assert event.diffs[0].file_path == "app/main.py"


def test_should_ignore_path_supports_global_and_negated_patterns() -> None:
    """验证全局规则支持类似 .gitignore 的忽略和反向包含语义。"""
    assert should_ignore_path("docs/guide.md", global_patterns=["*.md"]) is True
    assert should_ignore_path("docs/README.md", global_patterns=["*.md", "!README.md"]) is False


def test_build_commit_events_skips_global_ignored_diff_path() -> None:
    """验证全局 Ignore 会在网关侧过滤掉不需要下发的文件。"""
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithMarkdownDiff(),
        global_ignore_patterns=[".md"],
    )

    assert events == []


def test_build_commit_events_skips_repo_ignored_diff_path() -> None:
    """验证仓库级 Ignore 只对当前仓库的 diff 路径生效。"""
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithRepoIgnoredDiff(),
        repo_ignore_patterns=["generated/"],
    )

    assert events == []


def test_build_commit_url_strips_git_suffix() -> None:
    """验证预过滤阶段生成的 commit URL 与主服务入库值一致。"""
    assert build_commit_url("https://gitlab.example.com/group/project.git", "abc123") == "https://gitlab.example.com/group/project/-/commit/abc123"


def test_filter_existing_commit_shas_skips_commits_already_in_main_service() -> None:
    """验证 gateway 仍可按主服务返回结果过滤重复提交。"""
    filtered = filter_existing_commit_shas(
        repo_url="https://gitlab.example.com/group/project.git",
        commit_shas=["abc123", "def456"],
        existing_commit_urls={"https://gitlab.example.com/group/project/-/commit/abc123"},
    )

    assert filtered == ["def456"]


def test_build_commit_events_skips_when_commit_diff_is_empty() -> None:
    """验证当 commit diff 为空时会直接跳过。"""
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithEmptyDiff(),
    )

    assert events == []


def test_build_commit_events_skips_merge_commit() -> None:
    """验证 merge commit 不会被下发。"""
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithMergeCommit(),
    )

    assert events == []


def test_build_commit_events_skips_message_with_merge_keyword() -> None:
    """验证 message 包含 Merge 时会被直接过滤。"""
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithFilteredMessage("Merge branch 'feature/demo' into 'main'"),
    )

    assert events == []


def test_build_commit_events_skips_message_with_chinese_merge_keyword() -> None:
    """验证 message 包含中文“合并”时会被直接过滤。"""
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithFilteredMessage("合并 develop 到 main"),
    )

    assert events == []


def test_build_commit_events_skips_message_with_cherry_pick_keyword() -> None:
    """验证 message 包含 cherry pick 时会被直接过滤。"""
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithFilteredMessage("Cherry Pick fix: sync hotfix"),
    )

    assert events == []


def test_build_commit_events_skips_message_with_cherry_pick_hyphen_keyword() -> None:
    """验证 message 包含 cherry-pick 时会被直接过滤。"""
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithFilteredMessage("manual cherry-pick from release branch"),
    )

    assert events == []


def test_resolve_commit_shas_skips_compare_when_before_is_zero_sha() -> None:
    """验证新分支首次推送场景不会调用 compare API。"""
    service = _FakeCompareService(compared=["should-not-be-used"])
    context = GitLabPushContext(
        event_name="Push Hook",
        delivery_id="evt-1",
        project_web_url="https://gitlab.example.com/group/project",
        before="0" * 40,
        after="abc123",
        branch="feature/demo",
        commit_shas=["abc123"],
        total_commits_count=2,
    )

    resolved = resolve_commit_shas(context, service)

    assert resolved == ["abc123"]
    assert service.called is False


def test_resolve_commit_shas_falls_back_when_compare_returns_empty() -> None:
    """验证 compare 结果为空时回退到 webhook 自带提交。"""
    service = _FakeCompareService(compared=[])
    context = GitLabPushContext(
        event_name="Push Hook",
        delivery_id="evt-1",
        project_web_url="https://gitlab.example.com/group/project",
        before="old",
        after="new",
        branch="main",
        commit_shas=["abc123"],
        total_commits_count=2,
    )

    resolved = resolve_commit_shas(context, service)

    assert resolved == ["abc123"]
    assert service.called is True


def test_normalize_repo_url_handles_git_suffix_and_trailing_slash() -> None:
    """验证仓库 URL 归一化可兼容 .git 和尾部斜杠。"""
    assert Normalizer.repo_url("http://172.16.0.9:30000/comm-plat/handle-data.git") == "http://172.16.0.9:30000/comm-plat/handle-data"
    assert Normalizer.repo_url("http://172.16.0.9:30000/comm-plat/handle-data/") == "http://172.16.0.9:30000/comm-plat/handle-data"


def test_repo_key_from_url_strips_host_and_port() -> None:
    """验证仓库 Key 会从 URL 路径部分提取，不包含主机和端口。"""
    assert (
        Normalizer.repo_key_from_url("http://172.16.0.13:30000/embeded/wireless/station/rh570/formal/zigbee/mcu/stable")
        == "embeded/wireless/station/rh570/formal/zigbee/mcu/stable"
    )


def test_receive_push_skips_kafka_send_when_events_are_empty(monkeypatch) -> None:
    """验证当所有提交都被过滤后，网关不会发送空消息。"""

    class _FakeKafkaProducer:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs
            self.called = False

        def publish_commit_events(self, events) -> dict[str, int]:
            del events
            self.called = True
            raise AssertionError("empty events should not be sent to kafka")

    fake_producer = _FakeKafkaProducer()

    class _FakeGitLabServiceForRoute:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def resolve_project_name(self) -> str:
            """返回当前测试仓库对应的项目名。"""
            return "group/project"

    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.KafkaEventProducer", lambda *args, **kwargs: fake_producer)
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.GitLabService", _FakeGitLabServiceForRoute)
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.build_commit_events", lambda **kwargs: [])

    settings = GatewaySettings(
        gitlab=GitLabSettings(webhook_token="secret"),
        repos=[
            RepoSettings(
                key="group/demo",
                web_url="https://gitlab.example.com/group/project",
                token="gitlab-token",
            )
        ],
        kafka=KafkaSettings(enabled=True, bootstrap_servers=["127.0.0.1:9092"], topic_code_events="code-events"),
        logging=LoggingSettings(),
    )
    app = FastAPI()
    app.state.gateway_settings = settings
    app.state.repo_by_url = build_repo_index(settings.repos)
    app.include_router(build_router())
    client = TestClient(app)

    response = client.post(
        "/webhooks/gitlab/push",
        headers={
            "X-Gitlab-Event": "Push Hook",
            "X-Gitlab-Token": "secret",
            "X-Gitlab-Event-UUID": "evt-empty-1",
        },
        json={
            "project": {"web_url": "https://gitlab.example.com/group/project"},
            "ref": "refs/heads/main",
            "before": "old",
            "after": "new",
            "total_commits_count": 1,
            "commits": [{"id": "abc123"}],
        },
    )

    assert response.status_code == 202
    assert response.json() == {"received": 1, "queued": 0, "skipped": 1}
    assert fake_producer.called is False


def test_receive_push_filters_existing_commits_before_loading_diff(monkeypatch) -> None:
    """验证网关会先调用 exists 接口过滤已入库 commit，再拉取 diff。"""

    class _FakeKafkaProducer:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def publish_commit_events(self, events) -> dict[str, int]:
            return {"queued": len(events)}

    class _FakeGitLabServiceForRoute:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def resolve_project_name(self) -> str:
            """返回当前测试仓库对应的项目名。"""
            return "group/project"

    class _FakeMainServiceClient:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def check_existing_commit_urls(self, commit_urls: list[str]) -> set[str]:
            assert commit_urls == [
                "https://gitlab.example.com/group/project/-/commit/abc123",
                "https://gitlab.example.com/group/project/-/commit/def456",
            ]
            return {"https://gitlab.example.com/group/project/-/commit/abc123"}

    captured: dict[str, object] = {}

    def _fake_build_commit_events(**kwargs):
        captured["commit_shas"] = kwargs["commit_shas"]
        captured["project_name"] = kwargs["project_name"]
        return []

    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.KafkaEventProducer", lambda *args, **kwargs: _FakeKafkaProducer())
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.GitLabService", _FakeGitLabServiceForRoute)
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.MainServiceClient", _FakeMainServiceClient)
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.build_commit_events", _fake_build_commit_events)

    settings = GatewaySettings(
        gitlab=GitLabSettings(webhook_token="secret"),
        repos=[
            RepoSettings(
                key="group/demo",
                web_url="https://gitlab.example.com/group/project",
                token="gitlab-token",
            )
        ],
        kafka=KafkaSettings(enabled=True, bootstrap_servers=["127.0.0.1:9092"], topic_code_events="code-events"),
        logging=LoggingSettings(),
    )
    app = FastAPI()
    app.state.gateway_settings = settings
    app.state.repo_by_url = build_repo_index(settings.repos)
    app.include_router(build_router())
    client = TestClient(app)

    response = client.post(
        "/webhooks/gitlab/push",
        headers={
            "X-Gitlab-Event": "Push Hook",
            "X-Gitlab-Token": "secret",
            "X-Gitlab-Event-UUID": "evt-filter-1",
        },
        json={
            "project": {"web_url": "https://gitlab.example.com/group/project"},
            "ref": "refs/heads/main",
            "before": "old",
            "after": "new",
            "total_commits_count": 2,
            "commits": [{"id": "abc123"}, {"id": "def456"}],
        },
    )

    assert response.status_code == 202
    assert response.json() == {"received": 2, "queued": 0, "skipped": 2}
    assert captured["commit_shas"] == ["def456"]
    assert captured["project_name"] == "group/project"


def test_receive_push_passes_global_and_repo_ignore_patterns(monkeypatch) -> None:
    """验证路由层会把全局和仓库级 Ignore 一并传给事件构建逻辑。"""

    class _FakeKafkaProducer:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def publish_commit_events(self, events) -> dict[str, int]:
            return {"queued": len(events)}

    class _FakeGitLabServiceForRoute:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def resolve_project_name(self) -> str:
            """返回当前测试仓库对应的项目名。"""
            return "group/project"

    captured: dict[str, object] = {}

    def _fake_build_commit_events(**kwargs):
        captured["global_ignore_patterns"] = kwargs["global_ignore_patterns"]
        captured["repo_ignore_patterns"] = kwargs["repo_ignore_patterns"]
        return []

    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.KafkaEventProducer", lambda *args, **kwargs: _FakeKafkaProducer())
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.GitLabService", _FakeGitLabServiceForRoute)
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.build_commit_events", _fake_build_commit_events)

    settings = GatewaySettings(
        gitlab=GitLabSettings(webhook_token="secret"),
        ignore=["*.md", "*.json"],
        repos=[
            RepoSettings(
                key="group/demo",
                web_url="https://gitlab.example.com/group/project",
                token="gitlab-token",
                ignore=["generated/", "!generated/keep.py"],
            )
        ],
        kafka=KafkaSettings(enabled=True, bootstrap_servers=["127.0.0.1:9092"], topic_code_events="code-events"),
        logging=LoggingSettings(),
    )
    app = FastAPI()
    app.state.gateway_settings = settings
    app.state.repo_by_url = build_repo_index(settings.repos)
    app.include_router(build_router())
    client = TestClient(app)

    response = client.post(
        "/webhooks/gitlab/push",
        headers={
            "X-Gitlab-Event": "Push Hook",
            "X-Gitlab-Token": "secret",
            "X-Gitlab-Event-UUID": "evt-ignore-1",
        },
        json={
            "project": {"web_url": "https://gitlab.example.com/group/project"},
            "ref": "refs/heads/main",
            "before": "old",
            "after": "new",
            "total_commits_count": 1,
            "commits": [{"id": "abc123"}],
        },
    )

    assert response.status_code == 202
    assert captured["global_ignore_patterns"] == ["*.md", "*.json"]
    assert captured["repo_ignore_patterns"] == ["generated/", "!generated/keep.py"]


def test_receive_push_continues_when_exists_api_is_unavailable(monkeypatch, caplog) -> None:
    """验证 exists 接口失败时会记录 warning，并继续后续 Kafka 链路。"""

    class _FakeKafkaProducer:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def publish_commit_events(self, events) -> dict[str, int]:
            return {"queued": len(events)}

    class _FakeGitLabServiceForRoute:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def resolve_project_name(self) -> str:
            """返回当前测试仓库对应的项目名。"""
            return "group/project"

    class _FakeMainServiceClient:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def check_existing_commit_urls(self, commit_urls: list[str]) -> set[str]:
            del commit_urls
            raise MainServiceError("exists unavailable")

    captured: dict[str, object] = {}

    def _fake_build_commit_events(**kwargs):
        captured["commit_shas"] = kwargs["commit_shas"]
        captured["project_name"] = kwargs["project_name"]
        return [object()]

    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.KafkaEventProducer", lambda *args, **kwargs: _FakeKafkaProducer())
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.GitLabService", _FakeGitLabServiceForRoute)
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.MainServiceClient", _FakeMainServiceClient)
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.build_commit_events", _fake_build_commit_events)

    settings = GatewaySettings(
        gitlab=GitLabSettings(webhook_token="secret"),
        repos=[
            RepoSettings(
                key="group/demo",
                web_url="https://gitlab.example.com/group/project",
                token="gitlab-token",
            )
        ],
        kafka=KafkaSettings(enabled=True, bootstrap_servers=["127.0.0.1:9092"], topic_code_events="code-events"),
        logging=LoggingSettings(),
    )
    app = FastAPI()
    app.state.gateway_settings = settings
    app.state.repo_by_url = build_repo_index(settings.repos)
    app.include_router(build_router())
    client = TestClient(app)

    with caplog.at_level("WARNING"):
        response = client.post(
            "/webhooks/gitlab/push",
            headers={
                "X-Gitlab-Event": "Push Hook",
                "X-Gitlab-Token": "secret",
                "X-Gitlab-Event-UUID": "evt-warning-1",
            },
            json={
                "project": {"web_url": "https://gitlab.example.com/group/project"},
                "ref": "refs/heads/main",
                "before": "old",
                "after": "new",
                "total_commits_count": 2,
                "commits": [{"id": "abc123"}, {"id": "def456"}],
            },
        )

    assert response.status_code == 202
    assert response.json() == {"received": 2, "queued": 1, "skipped": 1}
    assert captured["commit_shas"] == ["abc123", "def456"]
    assert captured["project_name"] == "group/project"
    assert "continue without pre-dedup" in caplog.text


def test_receive_push_archives_error_to_daily_jsonl(monkeypatch, tmp_path) -> None:
    """验证 webhook 请求报错时会按天落盘到固定 JSONL 文件。"""
    monkeypatch.setattr(gateway_error_archive, "WEBHOOK_ERROR_ARCHIVE_DIR", tmp_path)

    settings = GatewaySettings(
        gitlab=GitLabSettings(webhook_token="secret"),
        repos=[
            RepoSettings(
                key="group/demo",
                web_url="https://gitlab.example.com/group/project",
                token="gitlab-token",
            )
        ],
        kafka=KafkaSettings(enabled=True, bootstrap_servers=["127.0.0.1:9092"], topic_code_events="code-events"),
        logging=LoggingSettings(),
    )
    app = FastAPI()
    app.state.gateway_settings = settings
    app.state.repo_by_url = build_repo_index(settings.repos)
    app.include_router(build_router())
    client = TestClient(app)

    response = client.post(
        "/webhooks/gitlab/push",
        headers={
            "X-Gitlab-Event": "Push Hook",
            "X-Gitlab-Token": "bad-token",
            "X-Gitlab-Event-UUID": "evt-archive-1",
        },
        json={
            "project": {"web_url": "https://gitlab.example.com/group/project"},
            "ref": "refs/heads/main",
            "before": "old",
            "after": "new",
            "total_commits_count": 1,
            "commits": [{"id": "abc123"}],
        },
    )

    assert response.status_code == 401

    archived_files = list(tmp_path.glob("*.jsonl"))
    assert len(archived_files) == 1

    archived_record = json.loads(archived_files[0].read_text(encoding="utf-8").strip())
    assert archived_record["error_type"] == "http_exception"
    assert archived_record["status_code"] == 401
    assert archived_record["path"] == "/webhooks/gitlab/push"
    assert archived_record["detail"] == "Invalid webhook token"


def test_receive_push_uses_request_repo_url_and_derived_key_for_regex_fallback(monkeypatch) -> None:
    """验证正则兜底命中时，repo.url 取请求值，repo.key 从请求 URL 路径推导。"""

    class _FakeKafkaProducer:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def publish_commit_events(self, events) -> dict[str, int]:
            return {"queued": len(events)}

    captured: dict[str, object] = {}

    class _FakeGitLabServiceForRoute:
        def __init__(self, repo_web_url: str, token: str) -> None:
            captured["gitlab_repo_web_url"] = repo_web_url
            captured["gitlab_token"] = token

        def resolve_project_name(self) -> str:
            """返回当前测试仓库对应的项目名。"""
            return "upstream/project"

    def _fake_build_commit_events(**kwargs):
        captured["repo_key"] = kwargs["repo_key"]
        captured["repo_url"] = kwargs["repo_url"]
        captured["project_name"] = kwargs["project_name"]
        captured["commit_shas"] = list(kwargs["commit_shas"])
        return []

    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.KafkaEventProducer", lambda *args, **kwargs: _FakeKafkaProducer())
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.GitLabService", _FakeGitLabServiceForRoute)
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.build_commit_events", _fake_build_commit_events)

    settings = GatewaySettings(
        gitlab=GitLabSettings(webhook_token="secret"),
        repos=[
            RepoSettings(
                key="regex-fallback",
                web_url="http://172.16.0.9:30000/placeholder/repo",
                web_url_pattern=r"^http://172\.16\.0\.13:30000/embeded/.+$",
                token="gitlab-token",
            )
        ],
        kafka=KafkaSettings(enabled=True, bootstrap_servers=["127.0.0.1:9092"], topic_code_events="code-events"),
        logging=LoggingSettings(),
    )
    app = FastAPI()
    app.state.gateway_settings = settings
    app.state.repo_by_url = build_repo_index(settings.repos)
    app.include_router(build_router())
    client = TestClient(app)

    response = client.post(
        "/webhooks/gitlab/push",
        headers={
            "X-Gitlab-Event": "Push Hook",
            "X-Gitlab-Token": "secret",
            "X-Gitlab-Event-UUID": "evt-regex-1",
        },
        json={
            "project": {"web_url": "http://172.16.0.13:30000/embeded/wireless/station/rh570/formal/zigbee/mcu/stable.git"},
            "ref": "refs/heads/main",
            "before": "old",
            "after": "new",
            "total_commits_count": 1,
            "commits": [{"id": "abc123"}],
        },
    )

    assert response.status_code == 202
    assert response.json() == {"received": 1, "queued": 0, "skipped": 1}
    assert captured["gitlab_repo_web_url"] == "http://172.16.0.13:30000/embeded/wireless/station/rh570/formal/zigbee/mcu/stable"
    assert captured["gitlab_token"] == "gitlab-token"
    assert captured["repo_url"] == "http://172.16.0.13:30000/embeded/wireless/station/rh570/formal/zigbee/mcu/stable"
    assert captured["repo_key"] == "embeded/wireless/station/rh570/formal/zigbee/mcu/stable"
    assert captured["project_name"] == "upstream/project"
    assert captured["commit_shas"] == ["abc123"]


def test_kafka_event_producer_uses_author_email_as_key() -> None:
    """验证 Kafka 消息使用 AuthorPayload 作为分区 key。"""

    class _FakeFuture:
        def get(self, timeout: float) -> None:
            del timeout

    class _FakeProducer:
        def __init__(self) -> None:
            self.messages: list[dict[str, object]] = []
            self.flushed = 0

        def send(self, topic: str, *, key: bytes | None, value: dict[str, object]) -> _FakeFuture:
            self.messages.append({"topic": topic, "key": key, "value": value})
            return _FakeFuture()

        def flush(self) -> None:
            self.flushed += 1

    fake_producer = _FakeProducer()
    producer = KafkaEventProducer(
        KafkaSettings(enabled=True, bootstrap_servers=["127.0.0.1:9092"], topic_code_events="code-events"),
        producer_factory=lambda **kwargs: fake_producer,
    )
    events = build_commit_events(
        repo_key="group/demo",
        repo_url="https://gitlab.example.com/group/project",
        project_name="group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabService(),
    )

    result = producer.publish_commit_events(events)

    assert result == {"queued": 1}
    assert len(fake_producer.messages) == 1
    message = fake_producer.messages[0]
    assert message["topic"] == "code-events"
    assert message["key"] == b"alice@example.com"
    assert message["value"]["event"] == "git.commit"
    assert message["value"]["body"]["event_id"] == "evt-1:1"
    assert fake_producer.flushed == 1


def test_receive_push_continues_when_project_name_resolution_fails(monkeypatch, caplog) -> None:
    """验证获取项目名失败时只记录告警，并继续处理 webhook。"""

    class _FakeKafkaProducer:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def publish_commit_events(self, events) -> dict[str, int]:
            return {"queued": len(events)}

    class _FakeGitLabServiceForRoute:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def resolve_project_name(self) -> str | None:
            """模拟 GitLab 无法返回项目名。"""
            raise RuntimeError("gitlab unavailable")

    captured: dict[str, object] = {}

    def _fake_build_commit_events(**kwargs):
        captured["project_name"] = kwargs["project_name"]
        return [object()]

    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.KafkaEventProducer", lambda *args, **kwargs: _FakeKafkaProducer())
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.GitLabService", _FakeGitLabServiceForRoute)
    monkeypatch.setattr("git_webhook_gateway.app.api.webhooks.build_commit_events", _fake_build_commit_events)

    settings = GatewaySettings(
        gitlab=GitLabSettings(webhook_token="secret"),
        repos=[
            RepoSettings(
                key="group/demo",
                web_url="https://gitlab.example.com/group/project",
                token="gitlab-token",
            )
        ],
        kafka=KafkaSettings(enabled=True, bootstrap_servers=["127.0.0.1:9092"], topic_code_events="code-events"),
        logging=LoggingSettings(),
    )
    app = FastAPI()
    app.state.gateway_settings = settings
    app.state.repo_by_url = build_repo_index(settings.repos)
    app.include_router(build_router())
    client = TestClient(app)

    with caplog.at_level("WARNING"):
        response = client.post(
            "/webhooks/gitlab/push",
            headers={
                "X-Gitlab-Event": "Push Hook",
                "X-Gitlab-Token": "secret",
                "X-Gitlab-Event-UUID": "evt-project-name-warning-1",
            },
            json={
                "project": {"web_url": "https://gitlab.example.com/group/project"},
                "ref": "refs/heads/main",
                "before": "old",
                "after": "new",
                "total_commits_count": 1,
                "commits": [{"id": "abc123"}],
            },
        )

    assert response.status_code == 202
    assert response.json() == {"received": 1, "queued": 1, "skipped": 0}
    assert captured["project_name"] is None
    assert "Failed to resolve project name from GitLab" in caplog.text
