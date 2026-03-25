from __future__ import annotations

from collections.abc import Iterable
from fnmatch import fnmatch

from git_webhook_gateway.app.utils import Normalizer


def should_ignore_path(
    path: str | None,
    *,
    global_patterns: Iterable[str] | None = None,
    repo_patterns: Iterable[str] | None = None,
) -> bool:
    """按全局和仓库规则判断文件路径是否应被忽略。"""
    normalized_path = _normalize_path(path)
    if not normalized_path:
        return False

    matched = False
    for raw_pattern in [*_iter_patterns(global_patterns), *_iter_patterns(repo_patterns)]:
        is_negated = raw_pattern.startswith("!")
        pattern = raw_pattern[1:].strip() if is_negated else raw_pattern
        if not pattern:
            continue
        if _matches_pattern(normalized_path, pattern):
            matched = not is_negated
    return matched


def _iter_patterns(patterns: Iterable[str] | None) -> list[str]:
    """清洗规则列表，忽略空行和注释行。"""
    if not patterns:
        return []

    cleaned: list[str] = []
    for pattern in patterns:
        normalized = (pattern or "").strip()
        if not normalized or normalized.startswith("#"):
            continue
        cleaned.append(normalized)
    return cleaned


def _normalize_path(path: str | None) -> str:
    """统一路径分隔符并移除首尾斜杠，便于跨平台匹配。"""
    if not path:
        return ""
    return Normalizer.file_path(path).strip("/")


def _matches_pattern(path: str, pattern: str) -> bool:
    """按接近 .gitignore 的语义匹配单条规则。"""
    normalized_pattern = pattern.replace("\\", "/").strip()
    if not normalized_pattern:
        return False

    anchored = normalized_pattern.startswith("/")
    # 这行代码的作用是去除模式字符串（pattern）开头的所有斜杠，以便于后续无论规则是否以 / 开头都能统一匹配路径。
    trimmed_pattern = normalized_pattern.lstrip("/")
    # 这行代码的作用是获取路径的“基础名”，即去掉所有目录后只保留文件名部分。例如 "a/b/c.txt" 得到 "c.txt"。
    basename = path.rsplit("/", 1)[-1]

    if trimmed_pattern.endswith("/"):
        return _matches_directory_pattern(path, trimmed_pattern.rstrip("/"), anchored)

    if "/" not in trimmed_pattern:
        # 如果规则是以点号（.）开头，且未包含通配符（* 或 ?），那么判定文件名（basename）是否以该模式为后缀（忽略大小写）
        # 这主要用于匹配诸如 ".pyc"、".log" 这类扩展名
        if trimmed_pattern.startswith(".") and "*" not in trimmed_pattern and "?" not in trimmed_pattern:
            return basename.lower().endswith(trimmed_pattern.lower())
        return fnmatch(basename, trimmed_pattern)

    # 这一段用于处理是否将模式（pattern）匹配视为“锚定”于路径开头：
    # - 如果 anchored 为 True，说明模式以 / 开头，仅匹配与 path 完全对应的路径；
    # - 如果 anchored 为 False，说明模式可匹配路径的任意层级，此时会生成所有可能的后缀子路径候选。
    # 然后依次用 fnmatch 判断是否有任一候选与规则匹配，只要有一个匹配就返回 True。
    candidates = [path] if anchored else _build_suffix_candidates(path)
    return any(fnmatch(candidate, trimmed_pattern) for candidate in candidates)


def _matches_directory_pattern(path: str, pattern: str, anchored: bool) -> bool:
    """匹配目录规则，例如 `build/` 或 `docs/generated/`。"""
    candidates = [path] if anchored else _build_suffix_candidates(path)
    prefix = f"{pattern}/"
    return any(candidate == pattern or candidate.startswith(prefix) for candidate in candidates)


def _build_suffix_candidates(path: str) -> list[str]:
    """生成从每一层目录开始的后缀路径，用于支持非锚定规则匹配任意层级。"""
    parts = path.split("/")
    return ["/".join(parts[index:]) for index in range(len(parts))]
