from __future__ import annotations

import argparse
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)
ROOT_COMPANY_NAME = "安徽容知日新科技股份有限公司"


def _configure_logging(settings: Any) -> None:
    """根据项目配置初始化日志。"""
    logging_settings = getattr(settings, "logging", None)
    level = getattr(logging_settings, "level", "INFO") if logging_settings else "INFO"
    fmt = (
        getattr(logging_settings, "format", "%(asctime)s - %(levelname)s - %(message)s")
        if logging_settings
        else "%(asctime)s - %(levelname)s - %(message)s"
    )
    logging.basicConfig(level=level, format=fmt)


@dataclass(slots=True)
class DepartmentSnapshot:
    """表示导出后的飞书部门快照。"""

    open_department_id: str
    name: str
    parent_open_department_id: str | None
    member_count: int = 0


@dataclass(slots=True)
class UserSnapshot:
    """表示导出后的飞书用户快照。"""

    work_id: str | None
    feishu_name: str
    email: str | None
    user_id: str | None
    open_id: str | None
    primary_department_id: str | None
    primary_department_name: str | None
    primary_department_path: list[str] = field(default_factory=list)
    department_ids: list[str] = field(default_factory=list)
    department_names: list[str] = field(default_factory=list)


class FeishuClient:
    """封装飞书通讯录接口调用。"""

    BASE_URL = "https://open.feishu.cn/open-apis"

    def __init__(self, user_access_token: str, timeout: float = 30.0) -> None:
        """初始化飞书客户端。"""
        self._headers = {
            "Authorization": f"Bearer {user_access_token}",
            "Content-Type": "application/json",
        }
        self._timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """统一处理飞书 API 请求和错误。"""
        url = f"{self.BASE_URL}{path}"
        with httpx.Client(timeout=self._timeout) as client:
            response = client.request(
                method,
                url,
                headers=self._headers,
                params=params,
                json=json_body,
            )
            response.raise_for_status()
            payload = response.json()

        if payload.get("code") != 0:
            raise RuntimeError(
                f"飞书接口调用失败 path={path} code={payload.get('code')} msg={payload.get('msg')}"
            )

        return payload

    def get_department_detail(self, department_id: str) -> dict[str, Any]:
        """获取单个部门详情。"""
        payload = self._request(
            "GET",
            f"/contact/v3/departments/{department_id}",
            params={
                "department_id_type": "open_department_id",
                "user_id_type": "open_id",
            },
        )
        return payload.get("data", {}).get("department", {})

    def get_sub_departments(self, department_id: str, page_size: int = 50) -> list[dict[str, Any]]:
        """分页获取指定部门的直属子部门。"""
        departments: list[dict[str, Any]] = []
        page_token = ""

        while True:
            payload = self._request(
                "GET",
                f"/contact/v3/departments/{department_id}/children",
                params={
                    "department_id_type": "open_department_id",
                    "user_id_type": "open_id",
                    "page_size": page_size,
                    "page_token": page_token,
                },
            )
            data = payload.get("data", {})
            departments.extend(data.get("items") or [])
            if not data.get("has_more"):
                break
            page_token = data.get("page_token") or ""

        return departments

    def get_department_users(self, department_id: str, page_size: int = 50) -> list[dict[str, Any]]:
        """分页获取指定部门下的用户列表。"""
        users: list[dict[str, Any]] = []
        page_token = ""

        while True:
            payload = self._request(
                "GET",
                "/contact/v3/users",
                params={
                    "department_id": department_id,
                    "department_id_type": "open_department_id",
                    "user_id_type": "open_id",
                    "page_size": page_size,
                    "page_token": page_token,
                },
            )
            data = payload.get("data", {})
            users.extend(data.get("items") or [])
            if not data.get("has_more"):
                break
            page_token = data.get("page_token") or ""

        return users


class FeishuDirectoryExporter:
    """负责采集飞书部门树和用户。"""

    def __init__(self, client: FeishuClient) -> None:
        """初始化导出器。"""
        self._client = client

    def collect_departments(self, root_department_id: str) -> list[DepartmentSnapshot]:
        """从根部门开始收集整棵部门树。"""
        root_detail = self._client.get_department_detail(root_department_id)
        root_name = str(root_detail.get("name") or "").strip()
        if(root_department_id.__eq__("0")):
            root_name = "安徽容知日新科技股份有限公司"
        if not root_name:
            raise RuntimeError(f"飞书根部门缺少名称: {root_department_id}")

        departments: list[DepartmentSnapshot] = [
            DepartmentSnapshot(
                open_department_id=root_department_id,
                name=root_name,
                parent_open_department_id=None,
            )
        ]
        queue = [root_department_id]
        visited = {root_department_id}

        while queue:
            current_department_id = queue.pop(0)
            for item in self._client.get_sub_departments(current_department_id):
                child_department_id = str(item.get("open_department_id") or "").strip()
                if not child_department_id or child_department_id in visited:
                    continue

                child_detail = self._client.get_department_detail(child_department_id)
                child_name = str(child_detail.get("name") or item.get("name") or "").strip()
                if not child_name:
                    raise RuntimeError(f"飞书部门缺少名称: {child_department_id}")

                departments.append(
                    DepartmentSnapshot(
                        open_department_id=child_department_id,
                        name=child_name,
                        parent_open_department_id=current_department_id,
                    )
                )
                visited.add(child_department_id)
                queue.append(child_department_id)

        return departments

    def collect_users(self, departments: list[DepartmentSnapshot]) -> list[UserSnapshot]:
        """按部门收集用户，并按唯一键合并重复成员。"""
        department_name_map = {
            department.open_department_id: department.name for department in departments
        }
        users_by_key: dict[str, UserSnapshot] = {}

        for department in departments:
            department_users = self._client.get_department_users(department.open_department_id)
            department.member_count = len(department_users)

            for item in department_users:
                work_id = self._normalize_optional_text(item.get("employee_no"))
                user_id = self._normalize_optional_text(item.get("user_id"))
                open_id = self._normalize_optional_text(item.get("open_id"))
                feishu_name = self._normalize_optional_text(item.get("name")) or ""
                email = self._normalize_optional_text(item.get("email"))
                preferred_department_id = self._get_primary_department_id(
                    item.get("department_ids"),
                    department_name_map,
                ) or department.open_department_id
                user_key = work_id or user_id or open_id

                if not user_key:
                    logger.warning(
                        "发现无法建立唯一标识的飞书用户，已跳过 name=%s department=%s",
                        feishu_name,
                        department.name,
                    )
                    continue

                snapshot = users_by_key.get(user_key)
                if snapshot is None:
                    snapshot = UserSnapshot(
                        work_id=work_id,
                        feishu_name=feishu_name,
                        email=email,
                        user_id=user_id,
                        open_id=open_id,
                        primary_department_id=preferred_department_id,
                        primary_department_name=department_name_map.get(
                            preferred_department_id,
                            department.name,
                        ),
                    )
                    users_by_key[user_key] = snapshot

                if department.open_department_id not in snapshot.department_ids:
                    snapshot.department_ids.append(department.open_department_id)
                    snapshot.department_names.append(
                        department_name_map.get(department.open_department_id, department.name)
                    )

                if not snapshot.work_id and work_id:
                    snapshot.work_id = work_id
                if not snapshot.email and email:
                    snapshot.email = email
                if not snapshot.user_id and user_id:
                    snapshot.user_id = user_id
                if not snapshot.open_id and open_id:
                    snapshot.open_id = open_id
                if not snapshot.feishu_name and feishu_name:
                    snapshot.feishu_name = feishu_name

        users = list(users_by_key.values())
        users.sort(key=lambda item: ((item.work_id or ""), item.feishu_name))
        return users

    def build_worker_directory(
        self,
        *,
        root_department_id: str,
        departments: list[DepartmentSnapshot],
        users: list[UserSnapshot],
    ) -> dict[str, dict[str, Any]]:
        """将飞书用户快照转换为系统使用的 worker 映射 JSON。"""
        department_map = {
            department.open_department_id: department for department in departments
        }
        result: dict[str, dict[str, Any]] = {}
        for user in users:
            if not user.work_id:
                continue
            department_path = self._build_department_path(
                root_department_id=root_department_id,
                primary_department_id=user.primary_department_id,
                department_map=department_map,
            )
            user.primary_department_path = department_path
            result[user.work_id] = {
                "email": user.email,
                "name": user.feishu_name or None,
                "department_path": department_path,
            }
        return result

    @staticmethod
    def build_payload(
        *,
        root_department_id: str,
        departments: list[DepartmentSnapshot],
        users: list[UserSnapshot],
    ) -> dict[str, Any]:
        """构建调试用的完整导出结构。"""
        users_by_work_id = {
            user.work_id: {
                "feishu_name": user.feishu_name,
                "email": user.email,
                "user_id": user.user_id,
                "open_id": user.open_id,
                "primary_department_id": user.primary_department_id,
                "primary_department_name": user.primary_department_name,
                "primary_department_path": user.primary_department_path,
                "department_ids": user.department_ids,
                "department_names": user.department_names,
            }
            for user in users
            if user.work_id
        }

        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "root_department_id": root_department_id,
            "department_count": len(departments),
            "user_count": len(users),
            "mapped_work_id_count": len(users_by_work_id),
            "departments": [asdict(item) for item in departments],
            "users": [asdict(item) for item in users],
            "users_by_work_id": users_by_work_id,
        }

    @staticmethod
    def _get_primary_department_id(
        raw_department_ids: Any,
        department_name_map: dict[str, str],
    ) -> str | None:
        """从飞书用户信息中提取第一个有效部门。"""
        if not isinstance(raw_department_ids, list):
            return None

        for item in raw_department_ids:
            department_id = str(item).strip() if item is not None else ""
            if department_id and department_id in department_name_map:
                return department_id
        return None



    def _build_department_path(
        self,
        *,
        root_department_id: str,
        primary_department_id: str | None,
        department_map: dict[str, DepartmentSnapshot],
    ) -> list[str]:
        """从主部门沿父链回溯，构建到根部门的父子路径。"""
        if not primary_department_id:
            return []

        path: list[str] = []
        current_department_id = primary_department_id
        visited: set[str] = set()

        while current_department_id and current_department_id not in visited:
            visited.add(current_department_id)
            department = department_map.get(current_department_id)
            if department is None:
                break
            if department.name != ROOT_COMPANY_NAME:
                path.append(department.name)
            if current_department_id == root_department_id:
                break
            current_department_id = department.parent_open_department_id

        path.reverse()
        return [name for name in path if str(name).strip()]

    @staticmethod
    def _normalize_optional_text(value: Any) -> str | None:
        """将飞书返回字段清洗为去空白后的字符串。"""
        if value is None:
            return None
        text = str(value).strip()
        return text or None


def _parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="从飞书通讯录生成 feishu_users.json")
    parser.add_argument(
        "--config",
        type=str,
        default="config/settings.yaml",
        help="配置文件路径，默认读取 config/settings.yaml",
    )
    parser.add_argument(
        "--user-access-token",
        type=str,
        required=True,
        help="飞书 user_access_token，使用有通讯录读取权限的用户令牌",
    )
    parser.add_argument(
        "--root-department-id",
        type=str,
        default=None,
        help="根部门 open_department_id，不传则读取配置中的 feishu.root_department_id",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="config/feishu_users.json",
        help="输出 worker 映射文件路径，默认 config/feishu_users.json",
    )
    parser.add_argument(
        "--debug-output",
        type=str,
        default=None,
        help="可选，输出完整飞书导出 JSON 便于排查",
    )
    return parser.parse_args()


def main() -> None:
    """执行飞书通讯录同步并生成 worker 映射 JSON。"""
    args = _parse_args()
    settings = get_settings(args.config)
    _configure_logging(settings)

    configured_feishu = settings.feishu
    root_department_id = args.root_department_id or (
        configured_feishu.root_department_id if configured_feishu else None
    )
    if not root_department_id:
        raise RuntimeError("未提供根部门 ID，请传入 --root-department-id 或配置 feishu.root_department_id")

    client = FeishuClient(args.user_access_token)
    exporter = FeishuDirectoryExporter(client)

    logger.info("开始导出飞书通讯录，根部门: %s", root_department_id)
    departments = exporter.collect_departments(root_department_id)
    users = exporter.collect_users(departments)
    worker_directory = exporter.build_worker_directory(
        root_department_id=root_department_id,
        departments=departments,
        users=users,
    )

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(worker_directory, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if args.debug_output:
        debug_payload = exporter.build_payload(
            root_department_id=root_department_id,
            departments=departments,
            users=users,
        )
        debug_output_path = Path(args.debug_output)
        debug_output_path.parent.mkdir(parents=True, exist_ok=True)
        debug_output_path.write_text(
            json.dumps(debug_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("飞书完整导出调试文件已写入 %s", debug_output_path)

    logger.info(
        "feishu_users.json 生成完成，部门=%s 用户=%s worker映射=%s 输出=%s",
        len(departments),
        len(users),
        len(worker_directory),
        output_path,
    )


if __name__ == "__main__":
    main()
