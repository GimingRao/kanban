from __future__ import annotations

import os
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import Base
from app.core.models import CommitStat, Repo, User
from app.domain.processor.service import process_commit_stats

TEST_DATABASE_URL = "sqlite:///./test_agent_whitelist.db"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 模块加载时清理可能遗留的旧 db 文件，避免上一轮遗留数据干扰本轮测试。
_db_file_path = "./test_agent_whitelist.db"
if os.path.exists(_db_file_path):
    os.remove(_db_file_path)


def _make_diff() -> str:
    """构造一个简单的有效 diff 文本。"""
    return "--- a/main.py\n+++ b/main.py\n@@ -1,0 +1,2 @@\n+print('x')\n+print('y')\n"


def _make_repo(session: Session) -> Repo:
    """创建一个普通 Repo 并返回。"""
    repo = Repo(
        repo_key="group/agent-whitelist",
        name="group/agent-whitelist",
        web_url="https://example.com/group/agent-whitelist",
    )
    session.add(repo)
    session.flush()
    return repo


def test_agent_commit_all_lines_counted_as_ai() -> None:
    """测试 1：Agent 用户的 commit 全部新增行直接计为 AI 代码。

    即便没有任何 AICodeLine/AICodeRecord 数据，Agent 账号的 commit
    也应把 additions 全部计入 ai_generated_lines，且数据库中只产生 1 条 CommitStat。
    """
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        agent_user = User(git_name="agent-bot", worker_id="agent-001", is_agent=True)
        repo = _make_repo(session)
        session.add(agent_user)
        session.flush()

        additions = 5
        stats = [
            {
                "repo_id": repo.id,
                "user_id": agent_user.id,
                "commit_url": "https://example.com/group/agent-whitelist/-/commit/agent-1",
                "patch_fingerprint": "fingerprint-agent-commit-1",
                "committed_at": datetime.utcnow(),
                "additions": additions,
                "files_changed": 1,
                "message": "agent commit",
                "diff": _make_diff(),
            }
        ]

        process_commit_stats(session, stats)

        commits = session.query(CommitStat).all()
        assert len(commits) == 1
        assert commits[0].ai_generated_lines == additions
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_non_agent_commit_with_no_ai_data_counts_zero() -> None:
    """测试 2：非 Agent 用户的 commit 走正常行级匹配。

    没有任何 AI 代码行数据可供匹配时，ai_generated_lines 应保持为 0。
    """
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        normal_user = User(git_name="alice", worker_id="user-002", is_agent=False)
        repo = _make_repo(session)
        session.add(normal_user)
        session.flush()

        additions = 4
        stats = [
            {
                "repo_id": repo.id,
                "user_id": normal_user.id,
                "commit_url": "https://example.com/group/agent-whitelist/-/commit/human-1",
                "patch_fingerprint": "fingerprint-human-commit-1",
                "committed_at": datetime.utcnow(),
                "additions": additions,
                "files_changed": 1,
                "message": "human commit",
                "diff": _make_diff(),
            }
        ]

        process_commit_stats(session, stats)

        commits = session.query(CommitStat).all()
        assert len(commits) == 1
        assert commits[0].ai_generated_lines == 0
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_mixed_agent_and_human_batch() -> None:
    """测试 3：Agent 与非 Agent 用户混合批次。

    同一批次中 Agent 用户 A 的 commit 应全部计为 AI 代码，
    普通用户 B 的 commit 在无 AI 数据时 ai_generated_lines 应为 0。
    """
    Base.metadata.create_all(bind=engine)
    session: Session = TestingSessionLocal()
    try:
        agent_user = User(git_name="agent-bot", worker_id="agent-003", is_agent=True)
        human_user = User(git_name="bob", worker_id="user-003", is_agent=False)
        repo = _make_repo(session)
        session.add_all([agent_user, human_user])
        session.flush()

        agent_additions = 6
        human_additions = 3
        stats = [
            {
                "repo_id": repo.id,
                "user_id": agent_user.id,
                "commit_url": "https://example.com/group/agent-whitelist/-/commit/mixed-agent",
                "patch_fingerprint": "fingerprint-mixed-agent",
                "committed_at": datetime.utcnow(),
                "additions": agent_additions,
                "files_changed": 1,
                "message": "agent commit in mixed batch",
                "diff": _make_diff(),
            },
            {
                "repo_id": repo.id,
                "user_id": human_user.id,
                "commit_url": "https://example.com/group/agent-whitelist/-/commit/mixed-human",
                "patch_fingerprint": "fingerprint-mixed-human",
                "committed_at": datetime.utcnow(),
                "additions": human_additions,
                "files_changed": 1,
                "message": "human commit in mixed batch",
                "diff": _make_diff(),
            },
        ]

        process_commit_stats(session, stats)

        commits = session.query(CommitStat).order_by(CommitStat.user_id).all()
        assert len(commits) == 2

        agent_commit = next(c for c in commits if c.user_id == agent_user.id)
        human_commit = next(c for c in commits if c.user_id == human_user.id)

        # Agent 用户：全部新增行计入 AI 代码
        assert agent_commit.ai_generated_lines == agent_additions
        # 普通用户：无 AI 数据可匹配，应为 0
        assert human_commit.ai_generated_lines == 0
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
