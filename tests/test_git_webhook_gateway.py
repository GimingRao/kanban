from __future__ import annotations

from datetime import datetime

from git_webhook_gateway.app.api.webhooks import _normalize_repo_url
from git_webhook_gateway.app.schemas import GitLabPushContext
from git_webhook_gateway.app.services.event_builder import (
    build_commit_events,
    build_commit_url,
    extract_push_context,
    filter_existing_commit_shas,
    resolve_commit_shas,
)


class _FakeCommit:
    def __init__(self) -> None:
        self.message = "feat: add api"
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
    def get_commit(self, commit_sha: str) -> _FakeCommit:
        assert commit_sha == "abc123"
        return _FakeCommit()

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, object]]:
        assert commit_sha == "abc123"
        return []


class _FakeGitLabServiceWithMergeCommit:
    def get_commit(self, commit_sha: str) -> _FakeMergeCommit:
        assert commit_sha == "abc123"
        return _FakeMergeCommit()

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, object]]:
        raise AssertionError("merge commit should be skipped before diff is fetched")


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
        repo_name="demo",
        repo_url="https://gitlab.example.com/group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabService(),
    )

    assert len(events) == 1
    event = events[0]
    assert event.event_id == "evt-1:1"
    assert event.repo.name == "demo"
    assert event.commit.url.endswith("/commit/abc123")
    assert event.author.email == "alice@example.com"
    assert event.commit.committed_at == datetime.fromisoformat("2026-03-12T10:00:00+08:00")
    assert event.diffs[0].file_path == "app/main.py"


def test_build_commit_url_strips_git_suffix() -> None:
    """验证预过滤阶段生成的 commit URL 与主服务入库值一致。"""
    assert build_commit_url("https://gitlab.example.com/group/project.git", "abc123") == "https://gitlab.example.com/group/project/-/commit/abc123"


def test_filter_existing_commit_shas_skips_commits_already_in_main_service() -> None:
    """验证 gateway 会在构建事件前过滤主服务中已存在的提交。"""
    filtered = filter_existing_commit_shas(
        repo_url="https://gitlab.example.com/group/project.git",
        commit_shas=["abc123", "def456"],
        existing_commit_urls={"https://gitlab.example.com/group/project/-/commit/abc123"},
    )

    assert filtered == ["def456"]


def test_build_commit_events_skips_when_commit_diff_is_empty() -> None:
    """验证当 commit diff 为空时会直接跳过，避免触发下游非空校验。"""
    events = build_commit_events(
        repo_name="demo",
        repo_url="https://gitlab.example.com/group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithEmptyDiff(),
    )

    assert events == []


def test_build_commit_events_skips_merge_commit() -> None:
    """验证 merge commit 不会被下发到中心服务。"""
    events = build_commit_events(
        repo_name="demo",
        repo_url="https://gitlab.example.com/group/project",
        delivery_id="evt-1",
        commit_shas=["abc123"],
        gitlab_service=_FakeGitLabServiceWithMergeCommit(),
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
    """验证 compare 结果为空时回退到 webhook 自带提交，避免漏处理。"""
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
    assert _normalize_repo_url("http://172.16.0.9:30000/comm-plat/handle-data.git") == "http://172.16.0.9:30000/comm-plat/handle-data"
    assert _normalize_repo_url("http://172.16.0.9:30000/comm-plat/handle-data/") == "http://172.16.0.9:30000/comm-plat/handle-data"
