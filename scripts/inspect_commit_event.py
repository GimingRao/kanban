from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from git_webhook_gateway.app.core.config import RepoSettings, load_settings
from git_webhook_gateway.app.schemas import CommitEventBatch
from git_webhook_gateway.app.services.event_builder import build_commit_events
from git_webhook_gateway.app.services.gitlab_client import GitLabService
from git_webhook_gateway.app.utils import Normalizer


@dataclass(frozen=True)
class ParsedCommitUrl:
    """保存从 commit URL 中解析出的仓库地址和提交 SHA。"""

    repo_url: str
    commit_sha: str


@dataclass(frozen=True)
class RuntimeOptions:
    """保存脚本运行时需要的仓库和事件参数。"""

    repo_url: str
    repo_key: str
    token: str
    delivery_id: str


@dataclass(frozen=True)
class CommitInspectResult:
    """保存最终输出所需的 commit 摘要和 kanban body。"""

    commit_info: dict[str, Any]
    kanban_body: dict[str, Any]


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="根据 GitLab commit URL 生成提交信息和 kanban ingest body。")
    parser.add_argument("commit_url", help="GitLab commit 页面 URL，例如 https://gitlab.example.com/group/project/-/commit/abc123")
    parser.add_argument("--token", help="GitLab 访问令牌；未提供时优先从 gateway 配置中匹配仓库")
    parser.add_argument("--repo-key", help="显式指定下发到 kanban 的 repo.key")
    parser.add_argument("--delivery-id", default="manual-inspect", help="模拟 gateway 生成的 delivery_id，默认 manual-inspect")
    parser.add_argument("--config", help="gateway 配置文件路径，默认沿用现有 load_settings 的查找规则")
    parser.add_argument("--output", help="输出 JSON 文件路径；未提供时默认写入当前目录下的 commit_event_<sha>.json")
    parser.add_argument("--compact", action="store_true", help="以紧凑 JSON 输出，默认格式化输出")
    parser.add_argument("--print", action="store_true", dest="should_print", help="写入文件后，同时在控制台打印 JSON")
    return parser.parse_args()


def parse_commit_url(commit_url: str) -> ParsedCommitUrl:
    """解析 GitLab commit URL，提取仓库 URL 和 commit SHA。"""
    normalized_url = Normalizer.optional_string(commit_url)
    if not normalized_url:
        raise ValueError("commit_url 不能为空")

    parsed = urlsplit(normalized_url)
    path = parsed.path.rstrip("/")
    marker = "/-/commit/"
    if marker not in path:
        raise ValueError("仅支持 GitLab commit 页面 URL，格式需包含 '/-/commit/'")

    repo_path, commit_sha = path.split(marker, 1)
    normalized_sha = commit_sha.strip("/")
    if not repo_path or not normalized_sha:
        raise ValueError("commit_url 缺少仓库路径或 commit SHA")

    repo_url = f"{parsed.scheme}://{parsed.netloc}{repo_path}"
    normalized_repo_url = Normalizer.repo_url(repo_url)
    if not normalized_repo_url:
        raise ValueError("无法从 commit_url 解析仓库地址")

    return ParsedCommitUrl(repo_url=normalized_repo_url, commit_sha=normalized_sha)


def resolve_runtime_options(
    *,
    commit_url: str,
    token: str | None,
    repo_key: str | None,
    delivery_id: str,
    config_path: str | None,
) -> RuntimeOptions:
    """解析脚本运行参数，优先复用 gateway 已配置的仓库信息。"""
    parsed_commit = parse_commit_url(commit_url)
    configured_repo = find_repo_settings(parsed_commit.repo_url, config_path=config_path)

    resolved_token = token or (configured_repo.token if configured_repo else None)
    if not resolved_token:
        raise ValueError("未找到匹配仓库的 token，请通过 --token 显式传入，或在 gateway 配置中补齐仓库配置")

    resolved_repo_key = repo_key or (configured_repo.key if configured_repo else None) or Normalizer.repo_key_from_url(parsed_commit.repo_url)
    if not resolved_repo_key:
        raise ValueError("无法确定 repo.key，请通过 --repo-key 显式传入")

    return RuntimeOptions(
        repo_url=parsed_commit.repo_url,
        repo_key=resolved_repo_key,
        token=resolved_token,
        delivery_id=delivery_id,
    )


def find_repo_settings(repo_url: str, *, config_path: str | None) -> RepoSettings | None:
    """按归一化仓库地址查找 gateway 中的仓库配置。"""
    try:
        settings = load_settings(config_path)
    except FileNotFoundError:
        return None

    normalized_repo_url = Normalizer.repo_url(repo_url)
    if not normalized_repo_url:
        return None

    for item in settings.repos:
        if Normalizer.repo_url(item.web_url) == normalized_repo_url:
            return item
    return None


def build_batch_from_commit_url(
    *,
    commit_url: str,
    token: str,
    repo_key: str,
    delivery_id: str,
    gitlab_service_factory: Callable[[str, str], GitLabService] = GitLabService,
) -> CommitEventBatch:
    """按单个 commit URL 模拟 gateway 的事件构建过程。"""
    parsed_commit = parse_commit_url(commit_url)
    gitlab_service = gitlab_service_factory(parsed_commit.repo_url, token)
    commit = gitlab_service.get_commit(parsed_commit.commit_sha)
    events = build_commit_events(
        repo_key=repo_key,
        repo_url=parsed_commit.repo_url,
        delivery_id=delivery_id,
        commit_shas=[parsed_commit.commit_sha],
        gitlab_service=gitlab_service,
    )
    for event in events:
        setattr(event, "_source_parent_ids", list(getattr(commit, "parent_ids", []) or []))
    return CommitEventBatch(events=events)


def build_commit_summary(batch: CommitEventBatch) -> dict[str, Any]:
    """从标准事件中整理出便于查看的 commit 摘要。"""
    event = batch.events[0]
    parent_ids = list(getattr(event, "_source_parent_ids", []))
    return {
        "event_id": event.event_id,
        "source": event.source,
        "repo_key": event.repo.key,
        "repo_url": event.repo.url,
        "commit_url": event.commit.url,
        "message": event.commit.message,
        "committed_at": event.commit.committed_at.isoformat(),
        "author": {
            "name": event.author.name,
            "email": event.author.email,
        },
        "parent_ids": parent_ids,
        "parent_count": len(parent_ids),
        "diff_count": len(event.diffs),
        "files": [
            {
                "file_path": diff.file_path,
                "old_path": diff.old_path,
                "new_path": diff.new_path,
            }
            for diff in event.diffs
        ],
        "kanban_event_generated": True,
        "skip_reason": None,
    }


def build_commit_summary_from_raw_commit(
    *,
    commit: Any,
    repo_key: str,
    repo_url: str,
    commit_url: str,
    delivery_id: str,
    reason: str,
) -> dict[str, Any]:
    """直接基于 GitLab commit 详情生成摘要，兼容空事件场景。"""
    parent_ids = list(getattr(commit, "parent_ids", []) or [])
    committed_at = getattr(commit, "authored_date", None) or getattr(commit, "committed_date", None) or getattr(commit, "created_at", None)
    return {
        "event_id": f"{delivery_id}:1",
        "source": "gitlab-webhook",
        "repo_key": repo_key,
        "repo_url": repo_url,
        "commit_url": str(getattr(commit, "web_url", "") or commit_url),
        "message": getattr(commit, "message", None),
        "committed_at": committed_at,
        "author": {
            "name": getattr(commit, "author_name", None),
            "email": getattr(commit, "author_email", None),
        },
        "parent_ids": parent_ids,
        "parent_count": len(parent_ids),
        "diff_count": 0,
        "files": [],
        "kanban_event_generated": False,
        "skip_reason": reason,
    }


def inspect_commit(
    *,
    commit_url: str,
    token: str,
    repo_key: str,
    delivery_id: str,
    gitlab_service_factory: Callable[[str, str], GitLabService] = GitLabService,
) -> CommitInspectResult:
    """检查单个 commit，不可下发时返回空事件列表而不是抛错。"""
    parsed_commit = parse_commit_url(commit_url)
    gitlab_service = gitlab_service_factory(parsed_commit.repo_url, token)
    commit = gitlab_service.get_commit(parsed_commit.commit_sha)
    batch = build_batch_from_commit_url(
        commit_url=commit_url,
        token=token,
        repo_key=repo_key,
        delivery_id=delivery_id,
        gitlab_service_factory=gitlab_service_factory,
    )
    if batch.events:
        return CommitInspectResult(
            commit_info=build_commit_summary(batch),
            kanban_body=batch.model_dump(mode="json"),
        )

    return CommitInspectResult(
        commit_info=build_commit_summary_from_raw_commit(
            commit=commit,
            repo_key=repo_key,
            repo_url=parsed_commit.repo_url,
            commit_url=commit_url,
            delivery_id=delivery_id,
            reason="merge commit 或 diff 为空",
        ),
        kanban_body={"events": []},
    )


def build_output_payload(result: CommitInspectResult) -> dict[str, Any]:
    """生成最终输出结构，包含 commit 信息和发送给 kanban 的 body。"""
    return {
        "commit_info": result.commit_info,
        "kanban_body": result.kanban_body,
    }


def resolve_output_path(commit_url: str, output_path: str | None) -> Path:
    """解析输出文件路径；未显式指定时按 commit SHA 生成默认文件名。"""
    if output_path:
        return Path(output_path).expanduser().resolve()

    parsed_commit = parse_commit_url(commit_url)
    return Path.cwd() / f"commit_event_{parsed_commit.commit_sha}.json"


def main() -> int:
    """执行脚本主流程并将结果写入 JSON 文件。"""
    args = parse_args()
    options = resolve_runtime_options(
        commit_url=args.commit_url,
        token=args.token,
        repo_key=args.repo_key,
        delivery_id=args.delivery_id,
        config_path=args.config,
    )
    result = inspect_commit(
        commit_url=args.commit_url,
        token=options.token,
        repo_key=options.repo_key,
        delivery_id=options.delivery_id,
    )
    output = build_output_payload(result)
    output_path = resolve_output_path(args.commit_url, args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(output, ensure_ascii=False, indent=None if args.compact else 2)
    output_path.write_text(rendered, encoding="utf-8")
    if args.should_print:
        print(rendered)
    else:
        print(f"已写入: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
