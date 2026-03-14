from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import logging
import re
from typing import Any

from sqlalchemy.orm import Session
from tqdm import tqdm

from app.core.models import Repo, User
from app.domain.collector.filters import CommitContext, DiffContext, FilterProcessor
from app.domain.collector.gitlab import GitLabClient
from app.domain.collector.utils import build_moved_files_index, commit_exists
from app.domain.processor.filters import filter_lines
from app.domain.users import resolve_user

logger = logging.getLogger(__name__)


def _get_or_create_user(
    session: Session,
    author_email: str | None,
    author_name: str | None,
) -> User:
    """统一通过用户域服务解析 Git 提交作者。"""
    return resolve_user(
        session,
        git_name=(author_name or "").strip() or None,
        email=(author_email or "").strip().lower() or None,
    )


def _extract_added_lines(ext: str | None, diff_text: str) -> list[str]:
    """提取并过滤 diff 中的新增行（不含 '+' 前缀）。"""
    added_lines: list[str] = []
    for raw_line in diff_text.splitlines():
        if raw_line.startswith("+++ ") or raw_line.startswith("--- "):
            continue
        if raw_line.startswith("+"):
            added_lines.append(raw_line[1:])
    return filter_lines(ext, added_lines)


def _extract_deleted_lines(ext: str | None, diff_text: str) -> list[str]:
    """提取并过滤 diff 中的删除行（不含 '-' 前缀）。"""
    deleted_lines: list[str] = []
    for raw_line in diff_text.splitlines():
        if raw_line.startswith("+++ ") or raw_line.startswith("--- "):
            continue
        if raw_line.startswith("-"):
            deleted_lines.append(raw_line[1:])
    return filter_lines(ext, deleted_lines)


def _build_added_content(diff: dict[str, Any], added_lines: list[str]) -> str:
    if not added_lines:
        return ""
    old_path = diff.get("old_path") or diff.get("new_path") or ""
    new_path = diff.get("new_path") or diff.get("old_path") or ""
    lines = [f"--- a/{old_path}", f"+++ b/{new_path}"]
    lines.extend(f"+{line}" for line in added_lines)
    return "\n".join(lines)


def _normalize_line_for_fingerprint(line: str) -> str:
    """标准化代码行内容，用于构建稳定的 patch 指纹。"""
    return re.sub(r"\s+", "", line)


def _build_normalized_counter(lines: list[str]) -> Counter[str]:
    """将代码行按“去空白后内容”构建计数器，用于多重集抵消。"""
    return Counter(
        normalized
        for line in lines
        if (normalized := _normalize_line_for_fingerprint(line))
    )


def _count_normalized_added_lines(filtered_added: list[str]) -> int:
    """统计过滤后的规范化新增行总数。"""
    return sum(_build_normalized_counter(filtered_added).values())


def _count_effective_added_lines(
    filtered_added: list[str],
    filtered_deleted: list[str],
) -> int:
    """统计有效新增行数：同文件内先抵消空白等价的 +/- 行，再累计剩余新增。"""
    added_counter = _build_normalized_counter(filtered_added)
    if not added_counter:
        return 0

    deleted_counter = _build_normalized_counter(filtered_deleted)
    return sum(
        max(added_count - deleted_counter.get(normalized, 0), 0)
        for normalized, added_count in added_counter.items()
    )


def _count_added_lines(ext: str | None, diff_text: str) -> int:
    filtered_added = _extract_added_lines(ext, diff_text)
    filtered_deleted = _extract_deleted_lines(ext, diff_text)
    return _count_effective_added_lines(filtered_added, filtered_deleted)


def _build_diff_patch_signature(diff: dict[str, Any], added_lines: list[str]) -> str:
    """基于单文件新增内容生成稳定签名。"""
    normalized_path = (
        (diff.get("new_path") or diff.get("old_path") or "")
        .replace("\\", "/")
        .lower()
    )
    normalized_counter = Counter(
        normalized
        for line in added_lines
        if (normalized := _normalize_line_for_fingerprint(line))
    )
    if not normalized_counter:
        return f"{normalized_path}|no-added"
    serialized_lines = ";".join(
        f"{line}:{count}" for line, count in sorted(normalized_counter.items())
    )
    return f"{normalized_path}|{serialized_lines}"


def _build_patch_fingerprint(
    *,
    repo_id: int,
    additions: int,
    files_changed: int,
    diff_signatures: list[str],
    message: str | None,
) -> str:
    """生成 commit 级 patch 指纹，用于识别内容等价提交。"""
    parts = [
        f"repo={repo_id}",
        f"additions={additions}",
        f"files_changed={files_changed}",
    ]
    if diff_signatures:
        parts.extend(sorted(diff_signatures))
    else:
        parts.append(f"message={(message or '').strip().lower()}")
    material = "\n".join(parts)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _is_revert_commit(commit) -> bool:
    title = (commit.title or "").strip()
    return title.lower().startswith('revert "')


def _extract_reverted_sha_from_message(message: str | None) -> str | None:
    if not message:
        return None

    patterns = [
        r"This reverts commit ([0-9a-fA-F]{7,40})\b",
        r"This reverts ([0-9a-fA-F]{7,40})\b",
        r"Revert ([0-9a-fA-F]{7,40})\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, message, re.IGNORECASE)
        if match:
            return match.group(1).lower()

    return None


def _build_commit_url(repo_web_url: str | None, commit_sha: str, commit: Any) -> str:
    commit_web_url = getattr(commit, "web_url", None)
    if commit_web_url:
        return str(commit_web_url)
    normalized_repo_url = (repo_web_url or "").rstrip("/")
    if normalized_repo_url:
        return f"{normalized_repo_url}/-/commit/{commit_sha}"
    return commit_sha


class PreprocessingPass:
    """预处理阶段：识别被 revert 的 commits。"""

    @staticmethod
    def build(commits: list, session: Session) -> set[str]:
        reverted_shas: set[str] = set()

        for commit in commits:
            commit_sha = commit.id or commit.short_id
            if not commit_sha:
                continue
            if commit_exists(session, commit_sha):
                continue

            parents = commit.parent_ids or []
            if len(parents) > 1:
                continue

            if _is_revert_commit(commit):
                reverted_sha = _extract_reverted_sha_from_message(commit.message)
                if reverted_sha:
                    reverted_shas.add(reverted_sha)

        return reverted_shas


class CommitStatsBuilder:
    """Commit 统计构建器。"""

    def __init__(self, repo_id: int, session: Session, processor: FilterProcessor) -> None:
        self._repo_id = repo_id
        self._session = session
        self._processor = processor
        repo = session.get(Repo, repo_id)
        self._repo_web_url = repo.web_url if repo is not None else None

    def build(self, commit, diff_items: list[dict]) -> dict[str, Any]:
        moved_new_paths, moved_old_paths = build_moved_files_index(diff_items)
        diff_ctx = DiffContext(moved_new_paths, moved_old_paths)

        additions = 0
        files_changed = 0
        diff_signatures: list[str] = []
        diff_parts: list[str] = []

        for diff in diff_items:
            new_path = diff.get("new_path") or diff.get("old_path") or ""
            ext = f".{new_path.rsplit('.', 1)[-1]}" if "." in new_path else None

            diff_text = diff.get("diff") or ""
            added_lines = _extract_added_lines(ext, diff_text)
            deleted_lines = _extract_deleted_lines(ext, diff_text)

            added = _count_effective_added_lines(added_lines, deleted_lines)
            deleted = _count_normalized_added_lines(deleted_lines)
            diff_ctx.set_stats(added, deleted)

            if self._processor.should_skip_diff(diff, diff_ctx):
                continue

            diff_signatures.append(_build_diff_patch_signature(diff, added_lines))

            if added:
                files_changed += 1
                additions += added

            added_content = _build_added_content(diff, added_lines)
            if added_content:
                diff_parts.append(added_content)

        authored_date_raw = commit.authored_date or commit.committed_date or commit.created_at
        committed_at = (
            datetime.fromisoformat(authored_date_raw.replace("Z", "+00:00"))
            if authored_date_raw
            else datetime.utcnow()
        )

        user = _get_or_create_user(
            self._session,
            commit.author_email,
            commit.author_name,
        )

        commit_sha = commit.id or commit.short_id
        commit_url = _build_commit_url(self._repo_web_url, commit_sha, commit)
        patch_fingerprint = _build_patch_fingerprint(
            repo_id=self._repo_id,
            additions=additions,
            files_changed=files_changed,
            diff_signatures=diff_signatures,
            message=commit.message,
        )
        return {
            "repo_id": self._repo_id,
            "user_id": user.id,
            "commit_url": commit_url,
            "patch_fingerprint": patch_fingerprint,
            "committed_at": committed_at,
            "additions": additions,
            "files_changed": files_changed,
            "message": commit.message,
            "diff": "\n".join(diff_parts),
        }


def collect_commits(
    project_id: int,
    repo_id: int,
    since: str | None,
    branch: str,
    client: GitLabClient,
    session: Session,
) -> list[dict[str, Any]]:
    stats: list[dict[str, Any]] = []
    commits = list(client.list_commits(project_id, since, ref_name=branch))

    reverted_shas = PreprocessingPass.build(commits, session)
    processor = FilterProcessor()
    commit_ctx = CommitContext(repo_id, session, reverted_shas)
    stats_builder = CommitStatsBuilder(repo_id, session, processor)

    for commit in tqdm(commits, desc=f"Project {project_id}", unit="commit"):
        if processor.should_skip_commit(commit, commit_ctx):
            continue

        commit_sha = commit.id or commit.short_id
        diff_items = client.get_commit_diff(project_id, commit_sha)
        stats.append(stats_builder.build(commit, diff_items))

    return stats


def collect_commits_for_branches(
    project_id: int,
    repo_id: int,
    since_by_branch: dict[str, str | None],
    branches: list[str],
    client: GitLabClient,
    session: Session,
) -> dict[str, list[dict[str, Any]]]:
    stats_by_branch: dict[str, list[dict[str, Any]]] = {}
    for branch in branches:
        stats_by_branch[branch] = collect_commits(
            project_id,
            repo_id,
            since_by_branch.get(branch),
            branch,
            client,
            session,
        )
    return stats_by_branch


def collect_commits_by_shas(
    project_id: int,
    repo_id: int,
    branch: str,
    commit_shas: list[str],
    client: GitLabClient,
    session: Session,
) -> list[dict[str, Any]]:
    """根据指定的 commit SHA 列表收集 commit 统计数据。"""
    stats: list[dict[str, Any]] = []
    _ = branch
    commits = []
    input_count = len(commit_shas)
    fetched_count = 0
    skipped_by_filter = 0
    processed_count = 0
    for sha in commit_shas:
        commit = client.get_commit(project_id, sha)
        if commit:
            commits.append(commit)
            fetched_count += 1

    reverted_shas = PreprocessingPass.build(commits, session)
    processor = FilterProcessor()
    commit_ctx = CommitContext(repo_id, session, reverted_shas)
    stats_builder = CommitStatsBuilder(repo_id, session, processor)

    for commit in commits:
        if processor.should_skip_commit(commit, commit_ctx):
            skipped_by_filter += 1
            continue

        commit_sha = commit.id or commit.short_id
        diff_items = client.get_commit_diff(project_id, commit_sha)
        stats.append(stats_builder.build(commit, diff_items))
        processed_count += 1

    logger.info(
        "collect_commits_by_shas finished input=%s fetched=%s processed=%s skipped=%s repo_id=%s project_id=%s",
        input_count,
        fetched_count,
        processed_count,
        skipped_by_filter,
        repo_id,
        project_id,
    )

    return stats


def merge_branch_stats(
    stats_by_branch: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()

    for branch_stats in stats_by_branch.values():
        for item in branch_stats:
            commit_url = item.get("commit_url")
            if not commit_url or commit_url in seen:
                continue
            seen.add(commit_url)
            merged.append(item)

    return merged


def _commit_exists(session: Session, commit_ref: str) -> bool:
    return commit_exists(session, commit_ref)
