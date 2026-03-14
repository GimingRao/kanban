from __future__ import annotations

import argparse
import logging
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.models import Department, User


class FeishuClient:
    """飞书通讯录客户端。"""

    BASE_URL = "https://open.feishu.cn/open-apis"

    def __init__(self, user_access_token: str) -> None:
        """初始化飞书客户端。"""
        self._headers = {
            "Authorization": f"Bearer {user_access_token}",
            "Content-Type": "application/json",
        }

    def _get(self, path: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """发送 GET 请求并返回 JSON 结果。"""
        with httpx.Client() as client:
            response = client.get(f"{self.BASE_URL}{path}", params=params, headers=self._headers)
            response.raise_for_status()
            return response.json()

    def get_department_detail(self, department_id: str) -> dict[str, Any]:
        """查询单个部门详情。"""
        data = self._get(
            f"/contact/v3/departments/{department_id}",
            params={"department_id_type": "open_department_id", "user_id_type": "open_id"},
        )
        return data.get("data", {}).get("department", {}) if data.get("code") == 0 else {}

    def get_sub_departments(self, department_id: str) -> list[dict[str, Any]]:
        """分页获取子部门列表。"""
        departments: list[dict[str, Any]] = []
        page_token = ""

        while True:
            data = self._get(
                f"/contact/v3/departments/{department_id}/children",
                params={
                    "department_id_type": "open_department_id",
                    "user_id_type": "open_id",
                    "page_size": 50,
                    "page_token": page_token,
                },
            )
            if data.get("code") != 0:
                logging.error("获取子部门失败: department_id=%s code=%s msg=%s", department_id, data.get("code"), data.get("msg"))
                break

            payload = data.get("data", {})
            departments.extend(payload.get("items") or [])
            if not payload.get("has_more"):
                break
            page_token = payload.get("page_token", "")

        return departments

    def get_department_users(self, department_id: str, page_size: int = 50) -> list[dict[str, Any]]:
        """分页获取部门成员。"""
        users: list[dict[str, Any]] = []
        page_token = ""

        while True:
            data = self._get(
                "/contact/v3/users",
                params={
                    "department_id": department_id,
                    "department_id_type": "open_department_id",
                    "user_id_type": "open_id",
                    "page_size": page_size,
                    "page_token": page_token,
                },
            )
            if data.get("code") != 0:
                logging.error("获取部门成员失败: department_id=%s code=%s msg=%s", department_id, data.get("code"), data.get("msg"))
                break

            payload = data.get("data", {})
            users.extend(payload.get("items") or [])
            if not payload.get("has_more"):
                break
            page_token = payload.get("page_token", "")

        return users


class DepartmentImporter:
    """飞书部门同步器。"""

    def __init__(self, feishu_client: FeishuClient, session: Session) -> None:
        """初始化部门同步上下文。"""
        self.feishu_client = feishu_client
        self.session = session
        self.departments: list[dict[str, str | None]] = []
        self.dept_mapping: dict[str, int] = {}
        self.desired_department_ids: set[int] = set()

    def traverse_departments(self, root_open_dept_id: str) -> None:
        """递归拉取飞书部门树。"""
        visited: set[str] = set()
        root_detail = self.feishu_client.get_department_detail(root_open_dept_id)
        root_name = root_detail.get("name")
        if not root_name:
            raise RuntimeError(f"飞书根部门缺少名称: {root_open_dept_id}")

        self.departments.append(
            {"open_department_id": root_open_dept_id, "name": root_name, "parent_open_id": None}
        )
        visited.add(root_open_dept_id)

        def _walk(open_department_id: str) -> None:
            for item in self.feishu_client.get_sub_departments(open_department_id):
                child_open_id = item.get("open_department_id")
                if not child_open_id or child_open_id in visited:
                    continue
                detail = self.feishu_client.get_department_detail(child_open_id)
                dept_name = detail.get("name") or item.get("name")
                if not dept_name:
                    raise RuntimeError(f"飞书部门缺少名称: {child_open_id}")
                self.departments.append(
                    {
                        "open_department_id": child_open_id,
                        "name": dept_name,
                        "parent_open_id": open_department_id,
                    }
                )
                visited.add(child_open_id)
                _walk(child_open_id)

        _walk(root_open_dept_id)

    def create_departments(self) -> dict[str, int]:
        """按飞书树结构同步本地部门。"""
        stats = {"created": 0, "reused": 0, "total": len(self.departments)}
        pending = {str(item["open_department_id"]): item for item in self.departments}

        while pending:
            progressed = False
            for open_department_id in list(pending.keys()):
                item = pending[open_department_id]
                parent_open_id = item["parent_open_id"]
                if parent_open_id and parent_open_id not in self.dept_mapping:
                    continue

                parent_id = self.dept_mapping.get(str(parent_open_id)) if parent_open_id else None
                existing = self.session.execute(
                    select(Department).where(Department.name == item["name"], Department.parent_id == parent_id)
                ).scalars().first()

                if existing is None:
                    department = Department(name=str(item["name"]), parent_id=parent_id, path="pending")
                    self.session.add(department)
                    self.session.flush()
                    department.path = self._build_path(department.id, parent_id)
                    stats["created"] += 1
                    local_department = department
                else:
                    existing.path = self._build_path(existing.id, parent_id)
                    stats["reused"] += 1
                    local_department = existing

                self.dept_mapping[open_department_id] = int(local_department.id)
                self.desired_department_ids.add(int(local_department.id))
                pending.pop(open_department_id)
                progressed = True

            if not progressed:
                raise RuntimeError(f"部门树同步失败，存在未处理节点: {', '.join(pending.keys())}")

        return stats

    def delete_extra_departments(self) -> int:
        """删除不在飞书树中的本地部门。"""
        departments = self.session.execute(select(Department)).scalars().all()
        extras = [dept for dept in departments if dept.id not in self.desired_department_ids]
        extras.sort(key=lambda item: len(item.path or ""), reverse=True)

        for department in extras:
            for user in self.session.execute(select(User).where(User.department_id == department.id)).scalars():
                user.department_id = None
            self.session.delete(department)

        return len(extras)

    def validate_department_count(self) -> None:
        """校验本地部门总数与飞书树一致。"""
        local_count = int(self.session.execute(select(func.count(Department.id))).scalar() or 0)
        feishu_count = len(self.departments)
        if local_count != feishu_count:
            logging.warning("部门数量不一致: local=%s feishu=%s", local_count, feishu_count)

    def _build_path(self, department_id: int, parent_id: int | None) -> str:
        """构造部门树路径。"""
        if parent_id is None:
            return f"{department_id}/"
        parent = self.session.get(Department, parent_id)
        if parent is None:
            raise RuntimeError(f"父部门不存在: {parent_id}")
        return f"{parent.path}{department_id}/"


class UserImporter:
    """飞书用户同步器。"""

    def __init__(self, feishu_client: FeishuClient, session: Session, dept_mapping: dict[str, int]) -> None:
        """初始化用户同步上下文。"""
        self.feishu_client = feishu_client
        self.session = session
        self.dept_mapping = dept_mapping

    def import_users(self, open_department_ids: list[str]) -> dict[str, int]:
        """同步所有部门成员到用户表。"""
        stats = {"new": 0, "updated": 0}

        for open_dept_id in open_department_ids:
            department_id = self.dept_mapping.get(open_dept_id)
            if department_id is None:
                continue

            for feishu_user in self.feishu_client.get_department_users(open_dept_id):
                existing = self._find_user(feishu_user)
                user = existing or User()
                self._apply_feishu_user(user, feishu_user, department_id)
                if existing is None:
                    self.session.add(user)
                    self.session.flush()
                    stats["new"] += 1
                else:
                    stats["updated"] += 1

        return stats

    def _find_user(self, feishu_user: dict[str, Any]) -> User | None:
        """按新规则查找已存在用户。"""
        email = self._normalize(feishu_user.get("email"))
        git_name = self._normalize(feishu_user.get("name"))
        worker_id = self._normalize(feishu_user.get("employee_no"))

        if email:
            user = self.session.execute(select(User).where(User.email == email)).scalars().first()
            if user is not None:
                return user

        if git_name:
            user = self.session.execute(select(User).where(func.lower(User.git_name) == git_name.lower())).scalars().first()
            if user is not None:
                return user

        if worker_id:
            return self.session.execute(select(User).where(User.worker_id == worker_id)).scalars().first()

        return None

    def _apply_feishu_user(self, user: User, feishu_user: dict[str, Any], department_id: int) -> None:
        """把飞书字段写入新用户结构。"""
        git_name = self._normalize(feishu_user.get("name"))
        email = self._normalize(feishu_user.get("email"))
        worker_id = self._normalize(feishu_user.get("employee_no"))

        if git_name:
            user.git_name = git_name
        user.name = self._normalize(feishu_user.get("name"))
        user.email = email
        user.department_id = department_id

        if worker_id:
            conflict = self.session.execute(
                select(User).where(User.worker_id == worker_id, User.id != user.id)
            ).scalars().first()
            if conflict is None:
                user.worker_id = worker_id
            else:
                logging.warning("工号冲突，跳过绑定 worker_id=%s user_id=%s conflict_user_id=%s", worker_id, user.id, conflict.id)

    @staticmethod
    def _normalize(value: Any) -> str | None:
        """标准化可选字符串。"""
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None


def _configure_logging(settings: Any) -> None:
    """初始化日志。"""
    logging_settings = getattr(settings, "logging", None)
    level = getattr(logging_settings, "level", "INFO") if logging_settings else "INFO"
    fmt = getattr(logging_settings, "format", "%(asctime)s - %(levelname)s - %(message)s") if logging_settings else "%(asctime)s - %(levelname)s - %(message)s"
    logging.basicConfig(level=level, format=fmt)


def _parse_args() -> argparse.Namespace:
    """解析脚本参数。"""
    parser = argparse.ArgumentParser(description="飞书通讯录导入脚本")
    parser.add_argument("--config", type=str, default="config/settings.yaml", help="配置文件路径")
    parser.add_argument("--user-access-token", type=str, required=True, help="飞书 user_access_token")
    return parser.parse_args()


def main() -> None:
    """脚本入口。"""
    args = _parse_args()
    settings = get_settings(args.config)
    _configure_logging(settings)

    if not settings.feishu or not settings.feishu.root_department_id:
        logging.error("缺少飞书 root_department_id 配置")
        return

    feishu_client = FeishuClient(args.user_access_token)
    session_factory = get_session_factory()

    with session_factory() as session:
        department_importer = DepartmentImporter(feishu_client, session)
        department_importer.traverse_departments(settings.feishu.root_department_id)
        department_stats = department_importer.create_departments()
        deleted_count = department_importer.delete_extra_departments()
        department_importer.validate_department_count()

        user_importer = UserImporter(feishu_client, session, department_importer.dept_mapping)
        open_department_ids = [str(item["open_department_id"]) for item in department_importer.departments]
        user_stats = user_importer.import_users(open_department_ids)

        session.commit()

        logging.info(
            "导入完成: departments(total=%s created=%s reused=%s deleted=%s) users(new=%s updated=%s)",
            department_stats["total"],
            department_stats["created"],
            department_stats["reused"],
            deleted_count,
            user_stats["new"],
            user_stats["updated"],
        )


if __name__ == "__main__":
    main()
