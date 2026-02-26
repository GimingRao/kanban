from __future__ import annotations

import argparse
import logging

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.models import Department, User


def _configure_logging(settings) -> None:
    """初始化脚本日志配置。"""
    logging_settings = getattr(settings, "logging", None)
    level = getattr(logging_settings, "level", "INFO") if logging_settings else "INFO"
    fmt = (
        getattr(logging_settings, "format", "%(asctime)s - %(levelname)s - %(message)s")
        if logging_settings
        else "%(asctime)s - %(levelname)s - %(message)s"
    )
    logging.basicConfig(level=level, format=fmt)


class FeishuClient:
    """飞书 API 客户端封装。"""

    BASE_URL = "https://open.feishu.cn/open-apis"

    def __init__(self, app_id: str, app_secret: str):
        """初始化飞书客户端。

        Args:
            app_id: 飞书应用 ID
            app_secret: 飞书应用密钥
        """
        self.app_id = app_id
        self.app_secret = app_secret
        self.tenant_access_token = self._get_tenant_access_token()
        self.headers = {
            "Authorization": f"Bearer {self.tenant_access_token}",
            "Content-Type": "application/json",
        }

    def _get_tenant_access_token(self) -> str:
        """获取 tenant_access_token。

        Returns:
            str: tenant_access_token
        """
        url = f"{self.BASE_URL}/auth/v3/tenant_access_token/internal"
        payload = {
            "app_id": self.app_id,
            "app_secret": self.app_secret,
        }

        with httpx.Client() as client:
            resp = client.post(url, json=payload)
            data = resp.json()

            if data.get("code") == 0 and data.get("tenant_access_token"):
                return data["tenant_access_token"]

            logging.error("获取 tenant_access_token 失败: code=%s, msg=%s",
                         data.get("code"), data.get("msg"))
            raise Exception("无法获取飞书访问令牌")

    def search_department(self, name: str) -> str | None:
        """搜索部门并返回第一个匹配的 open_department_id。

        Args:
            name: 部门名称

        Returns:
            str | None: 部门的 open_department_id，未找到返回 None
        """
        url = f"{self.BASE_URL}/contact/v3/departments/search"
        payload = {"query": name}

        with httpx.Client() as client:
            resp = client.post(url, json=payload, headers=self.headers)
            data = resp.json()

            if data.get("code") == 0 and data.get("data", {}).get("items"):
                return data["data"]["items"][0]["department_id"]

            # 搜索失败可能是权限问题，尝试其他方式
            return None

    def find_department_by_name(self, name: str) -> str | None:
        """通过名称查找部门。

        Args:
            name: 部门名称

        Returns:
            str | None: 部门的 open_department_id
        """
        logging.info("正在搜索部门: %s", name)
        url = f"{self.BASE_URL}/contact/v3/departments/search"
        payload = {"query": name}

        with httpx.Client() as client:
            resp = client.post(url, json=payload, headers=self.headers)
            data = resp.json()

            if data.get("code") == 0 and data.get("data", {}).get("items"):
                return data["data"]["items"][0]["department_id"]

            return None

    def get_sub_departments(self, department_id: str) -> list:
        """获取子部门列表。

        Args:
            department_id: 部门的 open_department_id

        Returns:
            list: 子部门列表
        """
        url = f"{self.BASE_URL}/contact/v3/departments/{department_id}/children"
        params = {"department_id_type": "open_department_id"}

        with httpx.Client() as client:
            resp = client.get(url, params=params, headers=self.headers)
            data = resp.json()

            if data.get("code") == 0:
                return data.get("data", {}).get("items") or []

            logging.error("获取子部门失败: dept_id=%s, code=%s, msg=%s",
                         department_id, data.get("code"), data.get("msg"))
            return []

    def get_department_users(self, department_id: str, page_size: int = 50) -> list:
        """获取部门用户列表（处理分页）。

        Args:
            department_id: 部门的 open_department_id
            page_size: 每页数量

        Returns:
            list: 用户列表
        """
        users = []
        page_token = ""

        while True:
            url = f"{self.BASE_URL}/contact/v3/users/get_department_users"
            params = {
                "department_id": department_id,
                "department_id_type": "open_department_id",
                "user_id_type": "user_id",
                "page_size": page_size,
                "page_token": page_token,
            }

            with httpx.Client() as client:
                resp = client.get(url, params=params, headers=self.headers)
                data = resp.json()

                if data.get("code") == 0:
                    users.extend(data.get("data", {}).get("items") or [])
                    if not data.get("data", {}).get("has_more"):
                        break
                    page_token = data.get("data", {}).get("page_token", "")
                else:
                    logging.error("获取部门用户失败: dept_id=%s, code=%s, msg=%s",
                                department_id, data.get("code"), data.get("msg"))
                    break

        return users


class DepartmentImporter:
    """部门导入器。"""

    def __init__(self, feishu_client: FeishuClient, session):
        """初始化部门导入器。

        Args:
            feishu_client: 飞书客户端实例
            session: 数据库会话
        """
        self.feishu_client = feishu_client
        self.session = session
        self.dept_mapping = {}  # open_department_id -> department.id
        self.departments = []   # 收集的部门列表 (open_dept_id, name, parent_open_id)

    def traverse_departments(self, root_open_dept_id: str) -> None:
        """递归遍历部门树。

        Args:
            root_open_dept_id: 根部门的 open_department_id
        """
        def _traverse(open_dept_id: str, parent_open_id: str | None = None):
            sub_depts = self.feishu_client.get_sub_departments(open_dept_id)
            for dept in sub_depts:
                self.departments.append({
                    "open_department_id": dept.department_id,
                    "name": dept.name,
                    "parent_open_id": parent_open_id,
                })
                _traverse(dept.department_id, dept.department_id)

        # 从根部门开始遍历
        _traverse(root_open_dept_id, None)

    def create_departments(self) -> int:
        """按层级顺序创建部门。

        Returns:
            int: 创建的部门数量
        """
        created_count = 0
        # 按层级排序：先创建父部门
        self.departments.sort(key=lambda d: 0 if d["parent_open_id"] is None else 1)

        for dept_info in self.departments:
            # 检查是否已存在同名部门
            existing = self.session.execute(
                select(Department).where(Department.name == dept_info["name"])
            ).scalar_one_or_none()

            if existing:
                self.dept_mapping[dept_info["open_department_id"]] = existing.id
                logging.info("部门已存在: %s (ID: %s)", dept_info["name"], existing.id)
                continue

            # 确定父部门 ID
            parent_id = None
            if dept_info["parent_open_id"]:
                parent_id = self.dept_mapping.get(dept_info["parent_open_id"])

            # 创建部门（先添加再获取 ID 来生成 path）
            dept = Department(
                name=dept_info["name"],
                parent_id=parent_id,
                path="pending"
            )
            self.session.add(dept)
            self.session.flush()

            # 生成 path
            if parent_id is None:
                dept.path = f"{dept.id}/"
            else:
                parent = self.session.get(Department, parent_id)
                dept.path = f"{parent.path}{dept.id}/"

            self.dept_mapping[dept_info["open_department_id"]] = dept.id
            created_count += 1
            logging.info("创建部门: %s (ID: %s, Path: %s)", dept.name, dept.id, dept.path)

        return created_count


class UserImporter:
    """用户导入器。"""

    def __init__(self, feishu_client: FeishuClient, session, dept_mapping: dict):
        """初始化用户导入器。

        Args:
            feishu_client: 飞书客户端实例
            session: 数据库会话
            dept_mapping: open_department_id -> department.id 映射
        """
        self.feishu_client = feishu_client
        self.session = session
        self.dept_mapping = dept_mapping

    def get_or_create_user(self, feishu_user, department_id: int) -> User:
        """获取或创建用户。

        同名用户只更新部门，新用户创建记录。

        Args:
            feishu_user: 飞书用户对象
            department_id: 部门 ID

        Returns:
            User: 用户实例
        """
        # 按姓名查找现有用户
        existing_user = self.session.execute(
            select(User).where(User.name == feishu_user.name)
        ).scalar_one_or_none()

        if existing_user:
            # 同名用户：只更新部门
            existing_user.department_id = department_id
            logging.info("更新用户部门: %s -> 部门 ID: %s", existing_user.name, department_id)
            return existing_user

        # 新用户：创建记录
        user = User(
            name=feishu_user.name,
            username=feishu_user.name or feishu_user.user_id,
            worker_id=feishu_user.user_id,
            email=getattr(feishu_user, "email", None),
            gitlab_user_id=-1,
            department_id=department_id,
        )
        self.session.add(user)
        logging.info("创建用户: %s (工号: %s)", user.name, user.worker_id)
        return user

    def import_users(self, open_department_ids: list[str]) -> dict:
        """导入所有部门的用户。

        Args:
            open_department_ids: 部门的 open_department_id 列表

        Returns:
            dict: 统计信息 {"new": 新增数, "updated": 更新数}
        """
        stats = {"new": 0, "updated": 0}

        for open_dept_id in open_department_ids:
            department_id = self.dept_mapping.get(open_dept_id)
            if not department_id:
                continue

            users = self.feishu_client.get_department_users(open_dept_id)

            for feishu_user in users:
                existing_user = self.session.execute(
                    select(User).where(User.name == feishu_user.name)
                ).scalar_one_or_none()

                if existing_user:
                    stats["updated"] += 1
                else:
                    stats["new"] += 1

                self.get_or_create_user(feishu_user, department_id)

        return stats


def _parse_args() -> argparse.Namespace:
    """解析脚本参数。"""
    parser = argparse.ArgumentParser(description="飞书通讯录导入脚本")
    parser.add_argument(
        "--dept-name",
        type=str,
        default=None,
        help="根部门名称",
    )
    parser.add_argument(
        "--config",
        type=str,
        default="config/settings.yaml",
        help="配置文件路径",
    )
    return parser.parse_args()


def main() -> None:
    """执行飞书通讯录导入入口。"""
    args = _parse_args()
    settings = get_settings(args.config)
    _configure_logging(settings)

    # 检查飞书配置
    if not settings.feishu:
        logging.error("飞书配置缺失，请在 config/settings.yaml 中添加 feishu 配置项")
        return

    # 使用配置文件中的部门 ID
    root_dept_id = settings.feishu.root_department_id
    if not root_dept_id:
        logging.error("请在配置文件中设置 root_department_id")
        return

    logging.info("=" * 50)
    logging.info("飞书通讯录导入脚本")
    logging.info("=" * 50)
    logging.info("使用根部门 ID: %s", root_dept_id)

    # 初始化客户端和数据库会话
    feishu_client = FeishuClient(
        settings.feishu.app_id,
        settings.feishu.app_secret
    )
    session_factory = get_session_factory()

    with session_factory() as session:

        # 导入部门
        logging.info("开始导入部门...")
        dept_importer = DepartmentImporter(feishu_client, session)
        dept_importer.traverse_departments(root_dept_id)
        dept_count = dept_importer.create_departments()
        logging.info("部门导入完成，共 %d 个部门", dept_count)

        # 导入用户
        logging.info("开始导入用户...")
        user_importer = UserImporter(feishu_client, session, dept_importer.dept_mapping)
        open_dept_ids = [d["open_department_id"] for d in dept_importer.departments]
        user_stats = user_importer.import_users(open_dept_ids)
        logging.info("用户导入完成，新增 %d 个，更新 %d 个",
                    user_stats["new"], user_stats["updated"])

        # 提交事务
        session.commit()
        logging.info("=" * 50)
        logging.info("导入完成！")
        logging.info("=" * 50)


if __name__ == "__main__":
    main()
