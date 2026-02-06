"""AI 代码事件的存储处理器。"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import AICodeLine, AICodeRecord, Repo, User
from app.domain.ai_code_consumer.matcher import CodeMatcher
from app.domain.ai_code_consumer.parser import ParsedMessage

logger = logging.getLogger(__name__)


class Storage:
    """AI 代码事件的存储处理器。

    此类处理存储 AI 生成代码事件及相关数据的数据库操作。
    """

    def __init__(self) -> None:
        """初始化存储处理器。"""
        self._records_stored = 0
        self._lines_stored = 0
        self._errors = 0
        self._duplicates_skipped = 0
        self._matcher = CodeMatcher()

    def store_ai_code_event(
        self,
        session: Session,
        parsed: ParsedMessage,
    ) -> AICodeRecord | None:
        """在数据库中存储 AI 代码事件。

        此方法：
        1. 检查重复的 event_id
        2. 通过 repo_name 查找关联仓库
        3. 通过 worker_id 查找关联用户
        4. 从差异中提取添加的行
        5. 创建 AICodeRecord 和 AICodeLine 记录

        Args:
            session: 数据库会话
            parsed: 要存储的解析消息

        Returns:
            AICodeRecord | None: 创建的记录实例，重复或错误则返回 None
        """
        try:
            # 检查重复的 event_id
            if self._event_exists(session, parsed.event_id):
                self._duplicates_skipped += 1
                logger.info(f"Duplicate event_id skipped: {parsed.event_id}")
                return None

            # 通过 repo_name 查找仓库
            repo = self._matcher.find_repo_by_name(session, parsed.repo_name)
            if not repo:
                logger.warning(
                    f"Repo not found for repo_name: {parsed.repo_name}, "
                    f"event_id: {parsed.event_id}"
                )

            # 通过 worker_id 查找用户
            user = self._matcher.find_user_by_worker_id(session, parsed.worker_id)
            if not user:
                logger.warning(
                    f"User not found for worker_id: {parsed.worker_id}, "
                    f"event_id: {parsed.event_id}"
                )

            # 从差异中提取添加的行
            added_lines = self._matcher.extract_added_lines(parsed.diff_content)
            if parsed.lines_added is not None and parsed.lines_added != len(added_lines):
                logger.warning(
                    "Added line count mismatch for event_id=%s: "
                    "changes.added=%s, extracted_lines=%s",
                    parsed.event_id,
                    parsed.lines_added,
                    len(added_lines),
                )

            if not added_lines:
                logger.warning(
                    f"No added lines found in added_content for event_id: {parsed.event_id}, "
                    f"file_path: {parsed.file_path}"
                )
                # 即使没有提取到行，我们仍然创建记录，
                # 因为 diff_content 被存储以供参考

            # 创建 AI 代码记录
            record = AICodeRecord(
                event_id=parsed.event_id,
                worker_id=parsed.worker_id,
                ai_tool=parsed.ai_tool,
                timestamp=parsed.timestamp,
                repo_id=repo.id if repo else None,
                user_id=user.id if user else None,
                file_path=parsed.file_path,
                diff_content=parsed.diff_content,
                lines_added_total=len(added_lines),
                status="pending",
            )

            session.add(record)
            session.flush()  # 刷新以获取记录 ID

            # 存储单独的行
            self._store_lines(session, record, added_lines)

            self._records_stored += 1
            logger.info(
                f"Stored AI code record {record.event_id} "
                f"(repo_id: {record.repo_id}, user_id: {record.user_id}, "
                f"lines: {len(added_lines)})"
            )

            return record

        except Exception as e:
            self._errors += 1
            logger.error(f"Error storing AI code event: {e}", exc_info=True)
            raise

    def _event_exists(self, session: Session, event_id: str) -> bool:
        """检查具有给定 event_id 的事件是否已存在。

        Args:
            session: 数据库会话
            event_id: 要检查的事件 ID

        Returns:
            bool: 事件存在则返回 True，否则返回 False
        """
        stmt = select(AICodeRecord).where(AICodeRecord.event_id == event_id)
        existing = session.execute(stmt).scalars().first()
        return existing is not None

    def _store_lines(
        self,
        session: Session,
        record: AICodeRecord,
        added_lines: list[str],
    ) -> None:
        """为 AI 代码记录存储单独的行。

        Args:
            session: 数据库会话
            record: AI 代码记录
            added_lines: 添加的行内容列表（不含 '+' 前缀）
        """
        for line_number, line_content in enumerate(added_lines, start=1):
            normalized = self._normalize_line(line_content)

            ai_line = AICodeLine(
                record_id=record.id,
                line_number=line_number,
                line_content=line_content,
                line_content_normalized=normalized,
            )
            session.add(ai_line)
            self._lines_stored += 1

    def _normalize_line(self, line: str) -> str:
        """规范化行以便存储和匹配。

        规范化策略：
        1. 将制表符转换为 4 个空格
        2. 移除尾随空白

        Args:
            line: 要规范化的行内容

        Returns:
            str: 规范化后的行
        """
        # 将制表符转换为 4 个空格
        line = line.expandtabs(4)

        # 移除尾随空白
        line = line.rstrip()

        return line

    def update_record_status(
        self,
        session: Session,
        record: AICodeRecord,
        status: str,
    ) -> None:
        """更新 AI 代码记录的状态。

        Args:
            session: 数据库会话
            record: 要更新的 AI 代码记录
            status: 新状态（pending、partially_matched、fully_matched）

        Raises:
            ValueError: 如果状态无效
        """
        valid_statuses = ("pending", "partially_matched", "fully_matched")
        if status not in valid_statuses:
            raise ValueError(
                f"Invalid status: {status}. Valid statuses: {valid_statuses}"
            )

        record.status = status
        record.updated_at = datetime.utcnow()
        session.add(record)

        logger.debug(f"Updated record {record.event_id} status to {status}")

    def get_stats(self) -> dict[str, int]:
        """获取存储统计信息。

        Returns:
            dict: 统计信息字典
        """
        return {
            "records_stored": self._records_stored,
            "lines_stored": self._lines_stored,
            "errors": self._errors,
            "duplicates_skipped": self._duplicates_skipped,
        }

    def reset_stats(self) -> None:
        """重置存储统计信息。"""
        self._records_stored = 0
        self._lines_stored = 0
        self._errors = 0
        self._duplicates_skipped = 0
