from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit


class Normalizer:
    """集中管理跨模块复用的标准化规则。"""

    @staticmethod
    def optional_string(value: Any) -> str | None:
        """标准化可选字符串，去除首尾空白。"""
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    @staticmethod
    def email(value: Any) -> str | None:
        """标准化邮箱并统一转成小写。"""
        normalized = Normalizer.optional_string(value)
        if normalized is None:
            return None
        return normalized.lower()

    @staticmethod
    def repo_url(repo_url: str | None) -> str | None:
        """标准化仓库 URL，统一去除尾部斜杠和 .git 后缀。"""
        normalized = Normalizer.optional_string(repo_url)
        if not normalized:
            return None
        normalized = normalized.rstrip("/")
        if normalized.endswith(".git"):
            normalized = normalized[:-4]
        return normalized or None

    @staticmethod
    def repo_key_from_url(repo_url: str | None) -> str | None:
        """从仓库 URL 中提取去掉域名后的仓库路径作为 repo_key。"""
        normalized_url = Normalizer.repo_url(repo_url)
        if not normalized_url:
            return None

        path = urlsplit(normalized_url).path.strip("/")
        return path or None

    @staticmethod
    def file_path(path: str) -> str:
        """统一文件路径分隔符，便于跨来源比较。"""
        return path.replace("\\", "/").strip()

    @staticmethod
    def code_line(line: str) -> str:
        """统一代码行中的制表符和尾部空白。"""
        return line.expandtabs(4).rstrip()

    @staticmethod
    def escape_like_pattern(value: str, escape_char: str = "\\") -> str:
        """转义 SQL LIKE 模式中的通配符（%、_），用于拼接 LIKE 右侧。

        注意顺序：反斜杠本身必须先转义，再转义 % 和 _。
        """
        return (
            value.replace(escape_char, escape_char + escape_char)
            .replace("%", escape_char + "%")
            .replace("_", escape_char + "_")
        )
