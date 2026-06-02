"""rlhf.stores.base - RLHF 存储后端抽象基类。

定义了人类反馈数据持久化存储的统一接口。所有 RLHF 存储后端
（内存、文件、未来的 PostgreSQL 等）都必须实现此接口。

存储后端负责：
- 保存反馈记录
- 查询反馈（按会话、状态、分页）
- 构建偏好对比对（用于模型训练）
- 生成统计信息
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from src.rlhf.types import Feedback, PreferencePair


class RLHFStore(ABC):
    """RLHF 反馈存储后端抽象基类。

    所有存储实现必须继承此类并实现所有抽象方法。
    当前实现：
    - InMemoryRLHFStore: 内存存储，适合开发和测试
    - FileRLHFStore: 基于 JSONL 文件的持久化存储
    """

    @abstractmethod
    async def initialize(self) -> None:
        """初始化存储后端 —— 创建表/文件/连接等。

        应在应用启动时调用。
        """
        ...

    @abstractmethod
    async def save(self, feedback: Feedback) -> None:
        """保存一条反馈记录。

        Args:
            feedback: Feedback 对象。
        """
        ...

    @abstractmethod
    async def get(self, feedback_id: str) -> Feedback | None:
        """按 ID 获取反馈记录。

        Args:
            feedback_id: 反馈记录 ID。

        Returns:
            Feedback 对象或 None。
        """
        ...

    @abstractmethod
    async def query(
        self,
        session_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Feedback]:
        """查询反馈记录。

        Args:
            session_id: 可选，按会话过滤。
            status: 可选，按审核状态过滤。
            limit: 返回数量上限。
            offset: 分页偏移。

        Returns:
            匹配的 Feedback 列表。
        """
        ...

    @abstractmethod
    async def build_preference_pairs(
        self,
        min_score_delta: float = 1.0,
        limit: int = 1000,
    ) -> list[PreferencePair]:
        """从存储的反馈中构建偏好对比对。

        Args:
            min_score_delta: 最小评分差异阈值。
            limit: 最大返回对数。

        Returns:
            PreferencePair 列表。
        """
        ...

    @abstractmethod
    async def stats(self) -> dict[str, Any]:
        """获取反馈统计信息。

        Returns:
            统计信息字典（总数、平均分、分布等）。
        """
        ...

    @abstractmethod
    async def close(self) -> None:
        """释放存储资源。

        应在应用关闭时调用。
        """
        ...