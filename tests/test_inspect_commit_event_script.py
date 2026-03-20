from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

from git_webhook_gateway.app.schemas import CommitEventBatch

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "inspect_commit_event.py"
SPEC = importlib.util.spec_from_file_location("inspect_commit_event", SCRIPT_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class _FakeCommit:
    """构造测试用的 GitLab commit 对象。"""

    def __init__(self) -> None:
        self.message = "feat: add api"
        self.author_name = "Alice"
        self.author_email = "alice@example.com"
        self.committed_date = "2026-03-12T10:00:00+08:00"
        self.web_url = "https://gitlab.example.com/group/project/-/commit/abc123"
        self.parent_ids = ["parent-1"]


class _FakeGitLabService:
    """模拟脚本依赖的 GitLabService。"""

    def __init__(self, repo_web_url: str, token: str) -> None:
        """记录初始化参数，便于验证脚本传值。"""
        self.repo_web_url = repo_web_url
        self.token = token

    def get_commit(self, commit_sha: str) -> _FakeCommit:
        """返回固定的 commit 详情。"""
        assert commit_sha == "abc123"
        return _FakeCommit()

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, str]]:
        """返回固定的 diff 明细。"""
        assert commit_sha == "abc123"
        return [
            {
                "old_path": "app/main.py",
                "new_path": "app/main.py",
                "diff": "@@ -1 +1 @@\n-print(1)\n+print(2)",
            }
        ]


class _FakeGitLabServiceWithEmptyDiff:
    """模拟 diff 为空的 GitLabService。"""

    def __init__(self, repo_web_url: str, token: str) -> None:
        """记录初始化参数，便于验证脚本传值。"""
        self.repo_web_url = repo_web_url
        self.token = token

    def get_commit(self, commit_sha: str) -> _FakeCommit:
        """返回固定的 commit 详情。"""
        assert commit_sha == "abc123"
        return _FakeCommit()

    def get_commit_diff(self, commit_sha: str) -> list[dict[str, str]]:
        """返回空 diff，模拟不可下发场景。"""
        assert commit_sha == "abc123"
        return []


def test_parse_commit_url_extracts_repo_url_and_sha() -> None:
    """验证脚本能从 GitLab commit URL 中拆出仓库地址和 SHA。"""
    parsed = MODULE.parse_commit_url("https://gitlab.example.com/group/project/-/commit/abc123")

    assert parsed.repo_url == "https://gitlab.example.com/group/project"
    assert parsed.commit_sha == "abc123"


def test_build_batch_from_commit_url_matches_gateway_payload_shape() -> None:
    """验证脚本生成的 kanban body 结构与 gateway 下发格式一致。"""
    batch = MODULE.build_batch_from_commit_url(
        commit_url="https://gitlab.example.com/group/project/-/commit/abc123",
        token="gitlab-token",
        repo_key="group/project",
        delivery_id="manual-debug",
        gitlab_service_factory=_FakeGitLabService,
    )

    assert isinstance(batch, CommitEventBatch)
    dumped = batch.model_dump(mode="json")
    assert dumped == {
        "events": [
            {
                "event_id": "manual-debug:1",
                "source": "gitlab-webhook",
                "repo": {
                    "key": "group/project",
                    "url": "https://gitlab.example.com/group/project",
                },
                "commit": {
                    "url": "https://gitlab.example.com/group/project/-/commit/abc123",
                    "message": "feat: add api",
                    "committed_at": "2026-03-12T10:00:00+08:00",
                },
                "author": {
                    "name": "Alice",
                    "email": "alice@example.com",
                },
                "diffs": [
                    {
                        "file_path": "app/main.py",
                        "old_path": "app/main.py",
                        "new_path": "app/main.py",
                        "diff": "@@ -1 +1 @@\n-print(1)\n+print(2)",
                    }
                ],
            }
        ]
    }


def test_build_output_payload_contains_commit_info_and_kanban_body() -> None:
    """验证脚本输出同时包含 commit 摘要和 kanban 请求体。"""
    result = MODULE.inspect_commit(
        commit_url="https://gitlab.example.com/group/project/-/commit/abc123",
        token="gitlab-token",
        repo_key="group/project",
        delivery_id="manual-debug",
        gitlab_service_factory=_FakeGitLabService,
    )

    payload = MODULE.build_output_payload(result)

    assert payload["commit_info"]["commit_url"] == "https://gitlab.example.com/group/project/-/commit/abc123"
    assert payload["commit_info"]["diff_count"] == 1
    assert payload["commit_info"]["parent_ids"] == ["parent-1"]
    assert payload["commit_info"]["parent_count"] == 1
    assert payload["commit_info"]["kanban_event_generated"] is True
    assert payload["kanban_body"]["events"][0]["event_id"] == "manual-debug:1"


def test_resolve_output_path_uses_commit_sha_by_default() -> None:
    """验证未指定输出路径时会按 commit SHA 生成默认文件名。"""
    output_path = MODULE.resolve_output_path(
        "https://gitlab.example.com/group/project/-/commit/abc123",
        None,
    )

    assert output_path.name == "commit_event_abc123.json"


def test_inspect_commit_returns_empty_events_when_diff_is_empty() -> None:
    """验证 diff 为空时不抛错，而是返回空事件列表。"""
    result = MODULE.inspect_commit(
        commit_url="https://gitlab.example.com/group/project/-/commit/abc123",
        token="gitlab-token",
        repo_key="group/project",
        delivery_id="manual-debug",
        gitlab_service_factory=_FakeGitLabServiceWithEmptyDiff,
    )

    assert result.commit_info["kanban_event_generated"] is False
    assert result.commit_info["parent_ids"] == ["parent-1"]
    assert result.commit_info["skip_reason"] == "merge commit 或 diff 为空"
    assert result.kanban_body == {"events": []}
