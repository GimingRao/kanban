from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class FilterContext(ABC):
    """过滤上下文基类，携带过滤所需的额外信息。"""


class Filter(ABC):
    """过滤器基类，每个具体过滤器继承此类并实现 filter 方法。"""

    @abstractmethod
    def filter(self, target: Any, ctx: FilterContext) -> bool:
        """
        执行过滤逻辑。

        Returns:
            True 表示应该跳过（过滤掉），False 表示保留。
        """
        raise NotImplementedError
