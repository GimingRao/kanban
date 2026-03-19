from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.utils import Normalizer

logger = logging.getLogger(__name__)

_DEFAULT_WORKER_DIRECTORY = Path("config/feishu_users.json")


@dataclass(frozen=True)
class WorkerProfile:
    """飞书人员映射信息。"""

    worker_id: str
    email: str | None = None
    name: str | None = None
    department_path: tuple[str, ...] = ()


class WorkerDirectory:
    """从 JSON 文件读取 worker_id 和 email 到人员资料的映射。"""

    def __init__(self, profiles: dict[str, WorkerProfile]) -> None:
        """初始化人员目录并建立 email 索引。"""
        self._profiles = profiles
        self._profiles_by_email = self._build_email_index(profiles)

    def get(self, worker_id: str | None) -> WorkerProfile | None:
        """根据 worker_id 查询人员资料。"""
        if not worker_id:
            return None
        return self._profiles.get(Normalizer.optional_string(worker_id) or "")

    def get_by_email(self, email: str | None) -> WorkerProfile | None:
        """根据 email 查询人员资料。"""
        normalized_email = Normalizer.email(email)
        if not normalized_email:
            return None
        return self._profiles_by_email.get(normalized_email)

    def list_profiles(self) -> tuple[WorkerProfile, ...]:
        """返回目录中的全部人员资料。"""
        return tuple(self._profiles.values())

    def _build_email_index(
        self,
        profiles: dict[str, WorkerProfile],
    ) -> dict[str, WorkerProfile]:
        """构建 email 到人员资料的索引。"""
        profiles_by_email: dict[str, WorkerProfile] = {}
        for profile in profiles.values():
            normalized_email = Normalizer.email(profile.email)
            if not normalized_email:
                continue
            profiles_by_email.setdefault(normalized_email, profile)
        return profiles_by_email


@lru_cache(maxsize=1)
def get_worker_directory(path: str | Path = _DEFAULT_WORKER_DIRECTORY) -> WorkerDirectory:
    """加载飞书导出的人员映射 JSON。"""
    file_path = Path(path)
    if not file_path.is_absolute():
        project_root = Path(__file__).resolve().parents[3]
        file_path = project_root / file_path

    if not file_path.exists():
        logger.info("worker directory json not found: %s", file_path)
        return WorkerDirectory({})

    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logger.exception("invalid worker directory json: %s", file_path)
        return WorkerDirectory({})

    return WorkerDirectory(_normalize_payload(payload))


def _normalize_payload(payload: Any) -> dict[str, WorkerProfile]:
    """标准化以 worker_id 为键的人员资料结构。"""
    if not isinstance(payload, dict):
        return {}

    profiles: dict[str, WorkerProfile] = {}
    for worker_id, raw in payload.items():
        if not isinstance(raw, dict):
            continue
        normalized_worker_id = Normalizer.optional_string(worker_id)
        if not normalized_worker_id:
            continue
        profiles[normalized_worker_id] = WorkerProfile(
            worker_id=normalized_worker_id,
            email=Normalizer.email(raw.get("email")),
            name=Normalizer.optional_string(raw.get("name")),
            department_path=_normalize_department_path(raw.get("department_path")),
        )
    return profiles


def _normalize_department_path(value: Any) -> tuple[str, ...]:
    """标准化从根到叶子的部门路径。"""
    if not isinstance(value, list):
        return ()

    normalized_items: list[str] = []
    for item in value:
        normalized_item = Normalizer.optional_string(item)
        if normalized_item:
            normalized_items.append(normalized_item)
    return tuple(normalized_items)
