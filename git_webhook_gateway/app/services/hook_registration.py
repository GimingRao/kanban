from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from git_webhook_gateway.app.services.gitlab_client import GitLabService

OLD_HOOK_URL = "http://192.168.2.121:8000/webhooks/gitlab/push"
NEW_HOOK_URL = "https://aihub.ronds.com/hook/webhooks/gitlab/push"
TARGET_HOOK_CONFIG = {
    "url": NEW_HOOK_URL,
    "push_events": True,
    "tag_push_events": False,
    "merge_requests_events": False,
    "enable_ssl_verification": False,
}
StatusType = Literal["old_hook_exists", "new_hook_exists", "no_matching_hook", "both_exist"]
ActionType = Literal["created", "updated", "noop"]


@dataclass(frozen=True)
class HookClassification:
    """保存目标 hook 的分类结果。"""

    status: StatusType
    old_hooks: list[dict[str, object]]
    new_hooks: list[dict[str, object]]


@dataclass(frozen=True)
class HookApplyResult:
    """保存 hook 协调后的结果。"""

    status: StatusType
    action: ActionType
    changed: bool
    message: str
    hooks: list[dict[str, object]]
    old_hooks: list[dict[str, object]]
    new_hooks: list[dict[str, object]]


def classify_hooks(hooks: list[dict[str, object]]) -> HookClassification:
    """按旧/新 URL 分类 hook。"""
    old_hooks = [item for item in hooks if item.get("url") == OLD_HOOK_URL]
    new_hooks = [item for item in hooks if item.get("url") == NEW_HOOK_URL]

    if old_hooks and new_hooks:
        return HookClassification(status="both_exist", old_hooks=old_hooks, new_hooks=new_hooks)
    if old_hooks:
        return HookClassification(status="old_hook_exists", old_hooks=old_hooks, new_hooks=[])
    if new_hooks:
        return HookClassification(status="new_hook_exists", old_hooks=[], new_hooks=new_hooks)
    return HookClassification(status="no_matching_hook", old_hooks=[], new_hooks=[])


def matches_target_hook_config(hook: dict[str, object]) -> bool:
    """判断 hook 是否匹配目标关键配置。"""
    return all(hook.get(field_name) == expected_value for field_name, expected_value in TARGET_HOOK_CONFIG.items())


def build_target_hook_payload(webhook_token: str) -> dict[str, object]:
    """构建目标 hook 的写入参数。"""
    payload = dict(TARGET_HOOK_CONFIG)
    if webhook_token:
        payload["token"] = webhook_token
    return payload


def find_matching_hook(hooks: list[dict[str, object]]) -> dict[str, object] | None:
    """在 hook 列表中查找与目标关键配置一致的 hook。"""
    for hook in hooks:
        if matches_target_hook_config(hook):
            return hook
    return None


def ensure_target_hook(*, service: GitLabService, webhook_token: str) -> HookApplyResult:
    """确保仓库存在目标 hook，并返回最终状态。"""
    initial_hooks = service.list_project_hooks()
    classification = classify_hooks(initial_hooks)
    payload = build_target_hook_payload(webhook_token)

    if classification.status == "old_hook_exists":
        hook_id = int(classification.old_hooks[0]["id"])
        service.update_project_hook(hook_id, **payload)
        return _build_apply_result(service=service, action="updated", success_message="已更新新的 hook")

    if classification.status == "no_matching_hook":
        service.create_project_hook(**payload)
        return _build_apply_result(service=service, action="created", success_message="已创建新的 hook")

    if classification.status == "new_hook_exists":
        return HookApplyResult(
            status=classification.status,
            action="noop",
            changed=False,
            message="已配置新 hook，无需修改",
            hooks=initial_hooks,
            old_hooks=classification.old_hooks,
            new_hooks=classification.new_hooks,
        )

    return HookApplyResult(
        status=classification.status,
        action="noop",
        changed=False,
        message="旧 hook 与新 hook 同时存在，未自动修改",
        hooks=initial_hooks,
        old_hooks=classification.old_hooks,
        new_hooks=classification.new_hooks,
    )


def _build_apply_result(*, service: GitLabService, action: ActionType, success_message: str) -> HookApplyResult:
    hooks = service.list_project_hooks()
    classification = classify_hooks(hooks)
    if find_matching_hook(hooks) is not None:
        return HookApplyResult(
            status=classification.status,
            action=action,
            changed=True,
            message=success_message,
            hooks=hooks,
            old_hooks=classification.old_hooks,
            new_hooks=classification.new_hooks,
        )
    action_label = "更新" if action == "updated" else "新建"
    return HookApplyResult(
        status=classification.status,
        action=action,
        changed=False,
        message=f"GitLab hook {action_label}未生效，请检查仓库 hook 状态",
        hooks=hooks,
        old_hooks=classification.old_hooks,
        new_hooks=classification.new_hooks,
    )
