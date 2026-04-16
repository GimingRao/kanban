from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from git_webhook_gateway.app.core.config import RepoSettings, load_settings
from git_webhook_gateway.app.services.gitlab_client import GitLabService
from git_webhook_gateway.app.services.hook_registration import (
    NEW_HOOK_URL,
    OLD_HOOK_URL,
    build_target_hook_payload,
    classify_hooks as classify_registered_hooks,
    find_matching_hook,
)
from git_webhook_gateway.app.utils import Normalizer

StatusType = Literal["old_hook_exists", "new_hook_exists", "no_matching_hook", "both_exist"]
ActionType = Literal["prompt_replace", "prompt_create", "noop"]

TARGET_HOOK_CONFIG = build_target_hook_payload("")
TARGET_HOOK_CONFIG.pop("token", None)

@dataclass(frozen=True)
class RuntimeOptions:
    """保存脚本运行时需要的仓库参数。"""

    input_value: str
    repo_key: str
    repo_url: str
    token: str
    webhook_token: str


@dataclass(frozen=True)
class RepoLookupResult:
    """保存仓库匹配结果。"""

    settings: RepoSettings
    repo_key: str
    repo_url: str


@dataclass(frozen=True)
class ScriptHookClassification:
    """保存脚本执行时使用的 hook 分类结果。"""

    status: StatusType
    action: ActionType
    old_hooks: list[dict[str, object]]
    new_hooks: list[dict[str, object]]


PromptFunc = Callable[[str], str]


def _classify_for_script(hooks: list[dict[str, object]]) -> ScriptHookClassification:
    """为脚本补充交互动作字段。"""
    base = classify_registered_hooks(hooks)
    if base.status == "old_hook_exists":
        action: ActionType = "prompt_replace"
    elif base.status == "no_matching_hook":
        action = "prompt_create"
    else:
        action = "noop"
    return ScriptHookClassification(status=base.status, action=action, old_hooks=base.old_hooks, new_hooks=base.new_hooks)


@dataclass(frozen=True)
class ActionResult:
    """保存脚本执行结果。"""

    status: StatusType
    action: ActionType | Literal["noop"]
    changed: bool
    message: str


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="检查 GitLab 仓库是否配置了目标 push hook，并按需交互更新。")
    parser.add_argument("repo", help="GitLab 仓库 URL 或 gateway 配置中的 repo.key")
    parser.add_argument("--token", help="GitLab 访问令牌；未提供时优先从 gateway 配置中匹配仓库")
    parser.add_argument("--config", help="gateway 配置文件路径，默认沿用现有 load_settings 的查找规则")
    parser.add_argument("--compact", action="store_true", help="以紧凑 JSON 输出结构化结果")
    return parser.parse_args()


def is_repo_url(value: str) -> bool:
    """判断输入是否为仓库 URL。"""
    normalized = Normalizer.optional_string(value)
    return bool(normalized and "://" in normalized)


def load_gateway_settings(config_path: str | None):
    """读取 gateway 配置；缺失时返回 None。"""
    try:
        return load_settings(config_path)
    except FileNotFoundError:
        return None


def find_repo_settings_by_key(repo_key: str, *, config_path: str | None) -> RepoSettings | None:
    """按 repo.key 查找 gateway 中的仓库配置。"""
    settings = load_gateway_settings(config_path)
    if settings is None:
        return None

    normalized_repo_key = Normalizer.optional_string(repo_key)
    if not normalized_repo_key:
        return None

    for item in settings.repos:
        if item.key == normalized_repo_key:
            return item
    return None


def find_repo_settings_by_url(repo_url: str, *, config_path: str | None) -> RepoLookupResult | None:
    """按归一化仓库地址查找 gateway 中的仓库配置。"""
    settings = load_gateway_settings(config_path)
    if settings is None:
        return None

    normalized_repo_url = Normalizer.repo_url(repo_url)
    if not normalized_repo_url:
        return None

    for item in settings.repos:
        normalized_item_url = Normalizer.repo_url(item.web_url)
        if normalized_item_url == normalized_repo_url:
            return RepoLookupResult(
                settings=item,
                repo_key=item.key,
                repo_url=normalized_item_url or item.web_url,
            )

    for item in settings.repos:
        pattern = Normalizer.optional_string(item.web_url_pattern)
        if not pattern:
            continue
        if re.fullmatch(pattern, normalized_repo_url):
            fallback_repo_key = Normalizer.repo_key_from_url(normalized_repo_url)
            if not fallback_repo_key:
                continue
            return RepoLookupResult(
                settings=item,
                repo_key=fallback_repo_key,
                repo_url=normalized_repo_url,
            )

    return None


def resolve_runtime_options(*, repo: str, token: str | None, config_path: str | None) -> RuntimeOptions:
    """解析脚本运行参数，优先复用 gateway 已配置的仓库信息。"""
    normalized_repo = Normalizer.optional_string(repo)
    if not normalized_repo:
        raise ValueError("repo 不能为空")

    settings = load_gateway_settings(config_path)
    webhook_token = settings.gitlab.webhook_token if settings is not None else ""

    if is_repo_url(normalized_repo):
        normalized_repo_url = Normalizer.repo_url(normalized_repo)
        if not normalized_repo_url:
            raise ValueError("无法解析 repo URL")
        configured_repo = find_repo_settings_by_url(normalized_repo_url, config_path=config_path)
        resolved_token = token or (configured_repo.settings.token if configured_repo else None)
        if not resolved_token:
            raise ValueError("未找到匹配仓库的 token，请通过 --token 显式传入，或在 gateway 配置中补齐仓库配置")
        resolved_repo_key = (configured_repo.repo_key if configured_repo else None) or Normalizer.repo_key_from_url(normalized_repo_url)
        if not resolved_repo_key:
            raise ValueError("无法确定 repo.key")
        return RuntimeOptions(
            input_value=normalized_repo,
            repo_key=resolved_repo_key,
            repo_url=(configured_repo.repo_url if configured_repo else normalized_repo_url),
            token=resolved_token,
            webhook_token=webhook_token,
        )

    configured_repo = find_repo_settings_by_key(normalized_repo, config_path=config_path)
    resolved_repo_url = Normalizer.repo_url(configured_repo.web_url) if configured_repo else None
    resolved_token = token or (configured_repo.token if configured_repo else None)
    if not resolved_repo_url:
        raise ValueError("未找到匹配 repo.key 的仓库配置，请传入仓库 URL，或在 gateway 配置中补齐仓库配置")
    if not resolved_token:
        raise ValueError("未找到匹配仓库的 token，请通过 --token 显式传入，或在 gateway 配置中补齐仓库配置")
    return RuntimeOptions(
        input_value=normalized_repo,
        repo_key=configured_repo.key,
        repo_url=resolved_repo_url,
        token=resolved_token,
        webhook_token=webhook_token,
    )


def list_hooks(
    *,
    repo_url: str,
    token: str,
    gitlab_service_factory: Callable[[str, str], GitLabService] = GitLabService,
) -> list[dict[str, object]]:
    """查询指定仓库的 project hooks。"""
    gitlab_service = gitlab_service_factory(repo_url, token)
    return gitlab_service.list_project_hooks()


def classify_hooks(hooks: list[dict[str, object]]) -> ScriptHookClassification:
    """按旧/新 URL 分类 hook，并返回脚本动作。"""
    return _classify_for_script(hooks)


def build_apply_failed_message(action_label: str) -> str:
    """生成 create/update 未生效时的错误提示。"""
    return f"GitLab hook {action_label}未生效，请检查仓库 hook 状态"


def prompt_user(message: str, *, input_func: PromptFunc = input) -> bool:
    """询问用户是否确认执行。"""
    answer = input_func(f"{message} [y/N]: ").strip().lower()
    return answer in {"y", "yes"}


def build_status_message(options: RuntimeOptions, classification: ScriptHookClassification) -> str:
    """生成当前仓库的状态提示。"""
    if classification.status == "old_hook_exists":
        return f"仓库 {options.repo_key} 存在旧 hook：{OLD_HOOK_URL}"
    if classification.status == "new_hook_exists":
        return f"仓库 {options.repo_key} 已配置新 hook：{NEW_HOOK_URL}"
    if classification.status == "both_exist":
        return f"仓库 {options.repo_key} 同时存在旧 hook 和新 hook，未自动修改"
    return f"仓库 {options.repo_key} 未发现旧/新目标 hook"


def build_success_message(action_label: str) -> str:
    """生成 create/update 成功提示。"""
    return f"已{action_label}新的 hook"


def verify_apply_result(*, service: GitLabService, action_label: str) -> ActionResult | None:
    """重新拉取 hooks，校验 create/update 是否真正生效。"""
    final_hook = find_matching_hook(service.list_project_hooks())
    if final_hook is not None:
        return ActionResult(status="new_hook_exists", action="noop", changed=True, message=build_success_message(action_label))
    return None


def apply_action(
    *,
    options: RuntimeOptions,
    classification: ScriptHookClassification,
    gitlab_service_factory: Callable[[str, str], GitLabService] = GitLabService,
    input_func: PromptFunc = input,
) -> ActionResult:
    """根据分类结果与用户确认执行更新或新建。"""
    service = gitlab_service_factory(options.repo_url, options.token)
    target_payload = build_target_hook_payload(options.webhook_token)

    if classification.status == "old_hook_exists":
        if not prompt_user(
            f"检测到旧地址 hook（{OLD_HOOK_URL}），是否替换为 {NEW_HOOK_URL}？",
            input_func=input_func,
        ):
            return ActionResult(status=classification.status, action=classification.action, changed=False, message="未执行修改")

        hook_id = int(classification.old_hooks[0]["id"])
        service.update_project_hook(hook_id, **target_payload)
        verified_result = verify_apply_result(service=service, action_label="更新")
        if verified_result is not None:
            return verified_result
        return ActionResult(status=classification.status, action=classification.action, changed=False, message=build_apply_failed_message("更新"))

    if classification.status == "no_matching_hook":
        if not prompt_user(
            f"未发现目标 hook，是否创建新的 hook：{NEW_HOOK_URL}？",
            input_func=input_func,
        ):
            return ActionResult(status=classification.status, action=classification.action, changed=False, message="未执行修改")

        service.create_project_hook(**target_payload)
        verified_result = verify_apply_result(service=service, action_label="创建")
        if verified_result is not None:
            return verified_result
        return ActionResult(status=classification.status, action=classification.action, changed=False, message=build_apply_failed_message("新建"))

    if classification.status == "new_hook_exists":
        return ActionResult(status=classification.status, action=classification.action, changed=False, message="已配置新 hook，无需修改")

    return ActionResult(status=classification.status, action=classification.action, changed=False, message="旧 hook 与新 hook 同时存在，未自动修改")


def build_output_payload(
    options: RuntimeOptions,
    hooks: list[dict[str, object]],
    classification: ScriptHookClassification,
    result: ActionResult | None = None,
) -> dict[str, object]:
    """生成最终输出结构。"""
    return {
        "repo": {
            "input": options.input_value,
            "repo_key": options.repo_key,
            "repo_url": options.repo_url,
        },
        "status": classification.status,
        "action": classification.action,
        "old_hooks": classification.old_hooks,
        "new_hooks": classification.new_hooks,
        "hooks": hooks,
        "hook_count": len(hooks),
        "changed": result.changed if result is not None else False,
        "message": result.message if result is not None else build_status_message(options, classification),
    }


def main() -> int:
    """执行脚本主流程并输出 hooks 信息。"""
    args = parse_args()
    options = resolve_runtime_options(repo=args.repo, token=args.token, config_path=args.config)
    hooks = list_hooks(repo_url=options.repo_url, token=options.token)
    classification = classify_hooks(hooks)
    print(build_status_message(options, classification))
    result = apply_action(options=options, classification=classification)
    final_hooks = list_hooks(repo_url=options.repo_url, token=options.token)
    final_classification = classify_hooks(final_hooks)

    if args.compact:
        print(json.dumps(build_output_payload(options, final_hooks, final_classification, result), ensure_ascii=False, separators=(",", ":")))
    else:
        print(result.message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
