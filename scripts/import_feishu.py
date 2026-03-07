from __future__ import annotations

import argparse
import logging

import httpx
from sqlalchemy import select, func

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

    def __init__(self, user_access_token: str):
        """初始化飞书客户端。

        Args:
            user_access_token: 飞书 user_access_token
        """
        self.user_access_token = user_access_token
        self.headers = {
            "Authorization": f"Bearer {self.user_access_token}",
            "Content-Type": "application/json",
        }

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
        """获取子部门列表（处理分页）。

        Args:
            department_id: 部门的 open_department_id

        Returns:
            list: 子部门列表
        """
        url = f"{self.BASE_URL}/contact/v3/departments/{department_id}/children"
        page_token = ""
        departments = []

        while True:
            params = {
                "department_id_type": "open_department_id",
                "page_size": 50,
                "user_id_type": "open_id",
                "page_token": page_token,
            }

            with httpx.Client() as client:
                resp = client.get(url, params=params, headers=self.headers)
                data = resp.json()

                if data.get("code") != 0:
                    logging.error("获取子部门失败: dept_id=%s, code=%s, msg=%s",
                                 department_id, data.get("code"), data.get("msg"))
                    break

                departments.extend(data.get("data", {}).get("items") or [])
                if not data.get("data", {}).get("has_more"):
                    break
                page_token = data.get("data", {}).get("page_token", "")

        return departments

    def get_department_detail(self, department_id: str) -> dict:
        """获取部门详情。"""
        url = f"{self.BASE_URL}/contact/v3/departments/{department_id}"
        params = {"department_id_type": "open_department_id", "user_id_type": "open_id"}
        with httpx.Client() as client:
            resp = client.get(url, params=params, headers=self.headers)
            data = resp.json()
            if data.get("code") == 0:
                return data.get("data", {}).get("department", {})
            return {}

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
            url = f"{self.BASE_URL}/contact/v3/users"
            params = {
                "department_id": department_id,
                "department_id_type": "open_department_id",
                "user_id_type": "open_id",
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
        self.desired_department_ids = set()  # 飞书部门树对应的本地部门 ID 集合

    def traverse_departments(self, root_open_dept_id: str) -> None:
        """递归遍历部门树。

        Args:
            root_open_dept_id: 根部门的 open_department_id
        """
        visited = set()

        # 先加入根部门，确保部门树完整
        root_detail = self.feishu_client.get_department_detail(root_open_dept_id)
        root_name = root_detail.get("name")
        if not root_name:
            raise RuntimeError(f"飞书根部门缺少名称: open_department_id={root_open_dept_id}")
        self.departments.append({
            "open_department_id": root_open_dept_id,
            "name": root_name,
            "parent_open_id": None,
        })
        visited.add(root_open_dept_id)

        def _traverse(open_dept_id: str):
            sub_depts = self.feishu_client.get_sub_departments(open_dept_id)
            for dept in sub_depts:
                child_open_dept_id = dept.get("open_department_id")
                if not child_open_dept_id or child_open_dept_id in visited:
                    continue

                detail = self.feishu_client.get_department_detail(child_open_dept_id)
                dept_name = detail.get("name") or dept.get("name")
                if not dept_name:
                    raise RuntimeError(f"飞书部门缺少名称: open_department_id={child_open_dept_id}")

                self.departments.append({
                    "open_department_id": child_open_dept_id,
                    "name": dept_name,
                    "parent_open_id": open_dept_id,
                })
                visited.add(child_open_dept_id)
                _traverse(child_open_dept_id)

        # 从根部门开始遍历
        _traverse(root_open_dept_id)

    def _calc_department_path(self, department_id: int, parent_id: int | None) -> str:
        """根据父部门计算 path。"""
        if parent_id is None:
            return f"{department_id}/"
        parent = self.session.get(Department, parent_id)
        if not parent:
            raise RuntimeError(f"父部门不存在，无法计算 path: parent_id={parent_id}")
        return f"{parent.path}{department_id}/"

    def create_departments(self) -> dict:
        """按飞书部门树同步本地部门（按名称匹配）。

        Returns:
            dict: 同步统计 {"created": 新建数, "reused": 复用数, "total": 飞书部门总数}
        """
        stats = {"created": 0, "reused": 0, "total": len(self.departments)}
        pending = {d["open_department_id"]: d for d in self.departments}

        while pending:
            progressed = False
            for open_department_id in list(pending.keys()):
                dept_info = pending[open_department_id]
                parent_open_id = dept_info["parent_open_id"]

                # 父部门尚未映射，跳过本轮
                if parent_open_id and parent_open_id not in self.dept_mapping:
                    continue

                parent_id = self.dept_mapping.get(parent_open_id) if parent_open_id else None

                # 同名且同父部门视为匹配
                existing = self.session.execute(
                    select(Department).where(
                        Department.name == dept_info["name"],
                        Department.parent_id == parent_id,
                    )
                ).scalars().first()

                if existing:
                    existing.path = self._calc_department_path(existing.id, parent_id)
                    self.dept_mapping[open_department_id] = existing.id
                    self.desired_department_ids.add(existing.id)
                    stats["reused"] += 1
                    logging.info("部门匹配成功: %s (ID: %s)", dept_info["name"], existing.id)
                else:
                    dept = Department(name=dept_info["name"], parent_id=parent_id, path="pending")
                    self.session.add(dept)
                    self.session.flush()
                    dept.path = self._calc_department_path(dept.id, parent_id)

                    self.dept_mapping[open_department_id] = dept.id
                    self.desired_department_ids.add(dept.id)
                    stats["created"] += 1
                    logging.info("创建部门: %s (ID: %s, Path: %s)", dept.name, dept.id, dept.path)

                pending.pop(open_department_id)
                progressed = True

            if not progressed:
                unresolved = ", ".join(pending.keys())
                raise RuntimeError(f"部门树解析失败，存在未能处理的部门: {unresolved}")

        return stats

    def delete_extra_departments(self) -> int:
        """删除本地多余部门，确保与飞书数量一致。"""
        all_departments = self.session.execute(select(Department)).scalars().all()
        extra_departments = [d for d in all_departments if d.id not in self.desired_department_ids]

        # 先处理深层节点，再处理父节点
        extra_departments.sort(key=lambda d: len(d.path or ""), reverse=True)

        for dept in extra_departments:
            users = self.session.execute(
                select(User).where(User.department_id == dept.id)
            ).scalars().all()
            for user in users:
                user.department_id = None
            self.session.delete(dept)
            logging.info("删除本地多余部门: %s (ID: %s)", dept.name, dept.id)

        return len(extra_departments)

    def validate_department_count(self) -> None:
        """校验本地部门数量与飞书一致。"""
        local_count = self.session.execute(select(func.count(Department.id))).scalar()
        feishu_count = len(self.departments)
        if local_count != feishu_count:
            logging.error(
                f"部门数量不一致: local={local_count}, feishu={feishu_count}"
            )
        else:
            logging.info("部门数量校验通过: local=%s, feishu=%s", local_count, feishu_count)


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

        # 获取当前最小的 gitlab_user_id (用于生成非真实的递减 ID)
        min_gitlab_id = self.session.execute(
            select(func.min(User.gitlab_user_id)).where(User.gitlab_user_id < 0)
        ).scalar()
        self._next_gitlab_id = min_gitlab_id - 1 if min_gitlab_id is not None else -1

    def _safe_update_worker_id(self, user: User, worker_id: str | None) -> None:
        """安全更新工号，避免唯一约束冲突。"""
        if not worker_id:
            return
        conflict_user = self.session.execute(
            select(User).where(User.worker_id == worker_id, User.id != user.id)
        ).scalars().first()
        if conflict_user:
            logging.warning(
                "工号冲突，跳过更新 worker_id: %s -> %s (已被 %s 占用)",
                user.name,
                worker_id,
                conflict_user.name,
            )
            return
        user.worker_id = worker_id

    def get_or_create_user(self, feishu_user: dict, department_id: int) -> User:
        """获取或创建用户。

        同名用户只更新部门，新用户创建记录。

        Args:
            feishu_user: 飞书用户对象
            department_id: 部门 ID

        Returns:
            User: 用户实例
        """
        worker_id = feishu_user.get("employee_no")
        feishu_email = (feishu_user.get("email") or "").strip()
        feishu_name = feishu_user.get("name")

        # 先按邮箱查重：邮箱相同则同步 name/worker_id/部门
        if feishu_email:
            existing_by_email = self.session.execute(
                select(User).where(User.email == feishu_email)
            ).scalars().first()
            if existing_by_email:
                existing_by_email.name = feishu_name
                existing_by_email.department_id = department_id
                self._safe_update_worker_id(existing_by_email, worker_id)
                logging.info("邮箱匹配并更新用户: %s (%s)", feishu_name, feishu_email)
                return existing_by_email

        # 再按工号查重：工号存在则同步到飞书部门
        if worker_id:
            existing_by_worker = self.session.execute(
                select(User).where(User.worker_id == worker_id)
            ).scalars().first()
            if existing_by_worker:
                existing_by_worker.department_id = department_id
                existing_by_worker.name = feishu_name
                logging.info("工号匹配并更新用户部门: %s (%s) -> 部门 ID: %s", existing_by_worker.name, worker_id, department_id)
                return existing_by_worker

        # 按姓名查找现有用户
        existing_user = self.session.execute(
            select(User).where(User.name == feishu_name)
        ).scalars().first()

        if existing_user:
            # 同名用户：更新部门与工号
            existing_user.department_id = department_id
            self._safe_update_worker_id(existing_user, worker_id)
            logging.info("更新用户部门: %s -> 部门 ID: %s", existing_user.name, department_id)
            return existing_user

        # 新用户：创建记录
        user = User(
            name=feishu_user.get("name"),
            username=feishu_user.get("name") or feishu_user.get("user_id", feishu_user.get("open_id")),
            worker_id=feishu_user.get("employee_no"),
            email=feishu_user.get("email"),
            gitlab_user_id=self._next_gitlab_id,
            department_id=department_id,
        )
        self._next_gitlab_id -= 1
        self.session.add(user)
        self.session.flush() # flush to ensure the new user's gitlab_user_id is available in the session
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
                worker_id = feishu_user.get("employee_no")
                feishu_email = (feishu_user.get("email") or "").strip()
                existing_user = None

                if feishu_email:
                    existing_user = self.session.execute(
                        select(User).where(User.email == feishu_email)
                    ).scalars().first()

                if not existing_user and worker_id:
                    existing_user = self.session.execute(
                        select(User).where(User.worker_id == worker_id)
                    ).scalars().first()

                if not existing_user:
                    existing_user = self.session.execute(
                        select(User).where(User.name == feishu_user.get("name"))
                    ).scalars().first()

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
    parser.add_argument(
        "--user-access-token",
        type=str,
        required=True,
        help="飞书 user_access_token（u- 开头）",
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
    feishu_client = FeishuClient(args.user_access_token)
    session_factory = get_session_factory()

    with session_factory() as session:

        # 导入部门
        logging.info("开始导入部门...")
        dept_importer = DepartmentImporter(feishu_client, session)
        dept_importer.traverse_departments(root_dept_id)
        dept_stats = dept_importer.create_departments()
        deleted_count = dept_importer.delete_extra_departments()
        dept_importer.validate_department_count()
        logging.info(
            "部门同步完成：飞书总数 %d，匹配复用 %d，新建 %d，删除多余 %d",
            dept_stats["total"],
            dept_stats["reused"],
            dept_stats["created"],
            deleted_count,
        )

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
