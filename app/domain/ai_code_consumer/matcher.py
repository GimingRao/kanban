"""AI 代码事件和提交的代码匹配器。"""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from app.core.models import AICodeLine, AICodeRecord, CommitStat, Repo, User
from app.domain.ai_code_consumer.parser import ParsedMessage

logger = logging.getLogger(__name__)


class CodeMatcher:
    """AI 生成代码事件与实际提交的匹配器。

    此类处理基于文件路径、时间和差异内容相似度将 AI 代码记录与提交匹配的逻辑。
    """

    def __init__(self) -> None:
        """初始化代码匹配器。"""
        self._matches_found = 0
        self._matches_attempted = 0

    def find_repo_by_name(
        self,
        session: Session,
        repo_name: str,
    ) -> Repo | None:
        """根据名称查找仓库。

        repo_name 应为 "group/project" 格式。
        此方法尝试匹配 repo_key 和 name 字段。

        Args:
            session: 数据库会话
            repo_name: 仓库名称，格式为 "group/project"

        Returns:
            Repo | None: 匹配的仓库，未找到则返回 None
        """
        if not repo_name:
            return None

        from sqlalchemy import select

        # 首先尝试与 repo_key 精确匹配
        stmt = select(Repo).where(Repo.repo_key == repo_name)
        repo = session.execute(stmt).scalars().first()

        if repo:
            logger.debug(f"Found repo by repo_key: {repo_name} -> {repo.id}")
            return repo

        # 尝试与 name 精确匹配
        stmt = select(Repo).where(Repo.name == repo_name)
        repo = session.execute(stmt).scalars().first()

        if repo:
            logger.debug(f"Found repo by name: {repo_name} -> {repo.id}")
            return repo

        # 尝试不区分大小写的匹配
        stmt = select(Repo).where(Repo.name.ilike(repo_name))
        repo = session.execute(stmt).scalars().first()

        if repo:
            logger.debug(f"Found repo by case-insensitive name: {repo_name} -> {repo.id}")
            return repo

        logger.warning(f"Repository not found: {repo_name}")
        return None

    def find_user_by_worker_id(
        self,
        session: Session,
        worker_id: str,
    ) -> User | None:
        """根据 worker_id 查找用户。

        Args:
            session: 数据库会话
            worker_id: 来自 AI 工具的工作器/用户标识符

        Returns:
            User | None: 匹配的用户，未找到则返回 None
        """
        if not worker_id or worker_id == "unknown":
            return None

        from sqlalchemy import select

        # 尝试精确匹配
        stmt = select(User).where(User.worker_id == worker_id)
        user = session.execute(stmt).scalars().first()

        if user:
            logger.debug(f"Found user by worker_id: {worker_id} -> {user.id}")
            return user

        logger.warning(f"User not found for worker_id: {worker_id}")
        return None

    def find_matching_commit(
        self,
        session: Session,
        record: AICodeRecord,
        time_window_minutes: int = 60,
    ) -> CommitStat | None:
        """为 AI 代码记录查找匹配的提交。

        Args:
            session: 数据库会话
            record: 要匹配的 AI 代码记录
            time_window_minutes: 搜索提交的时间窗口（分钟）

        Returns:
            CommitStat | None: 匹配的提交，未找到则返回 None
        """
        self._matches_attempted += 1

        # 在时间窗口内查询相同文件/仓库的提交
        # TODO: 实现实际的匹配逻辑
        # 此处为匹配算法的占位符

        logger.debug(
            f"Searching for commit match for record {record.event_id} "
            f"(worker: {record.worker_id}, file: {record.file_path})"
        )

        return None

    def calculate_diff_similarity(
        self,
        ai_diff: str,
        commit_diff: str,
    ) -> float:
        """计算两个差异之间的相似度。

        Args:
            ai_diff: AI 生成的差异
            commit_diff: 提交差异

        Returns:
            float: 0 到 1 之间的相似度分数
        """
        # TODO: 实现差异相似度计算
        # 可以使用：
        # - 逐行比较
        # - Levenshtein 距离
        # - 基于标记的比较
        return 0.0

    def extract_added_lines(self, diff_content: str) -> list[str]:
        """从统一差异中提取添加的行。

        提取所有以 '+' 开头的行（表示添加），
        排除：
        - 差异头部行（+++、---、@@）
        - 空行（仅空白字符）

        Args:
            diff_content: 统一差异内容

        Returns:
            list[str]: 添加的行内容列表（不含 '+' 前缀）
        """
        added_lines: list[str] = []

        for line in diff_content.splitlines():
            # 仅处理以 '+' 开头的行
            if not line.startswith("+"):
                continue

            # 跳过差异头部行
            if line.startswith("+++"):
                continue
            if line.startswith("---"):
                continue
            if line.startswith("@@"):
                continue

            # 提取内容（移除 '+' 前缀）
            content = line[1:]

            # 跳过空行
            if not content or content.isspace():
                continue

            added_lines.append(content)

        return added_lines

    def normalize_diff_line(self, line: str) -> str:
        """对差异行进行规范化以便比较。

        移除空白差异并规范化常见模式。

        Args:
            line: 要规范化的差异行

        Returns:
            str: 规范化后的行
        """
        # 移除前导 +/-
        if line.startswith(("+", "-", " ")):
            content = line[1:]
        else:
            content = line

        # 折叠所有空白
        content = re.sub(r"\s+", "", content)

        return content.strip()

    def get_stats(self) -> dict[str, int]:
        """获取匹配器统计信息。

        Returns:
            dict: 统计信息字典
        """
        return {
            "matches_attempted": self._matches_attempted,
            "matches_found": self._matches_found,
        }

    def reset_stats(self) -> None:
        """重置匹配器统计信息。"""
        self._matches_attempted = 0
        self._matches_found = 0
