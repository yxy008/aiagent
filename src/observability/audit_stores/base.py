"""observability.audit_stores.base - 审计存储后端抽象基类。

定义了可插拔审计日志存储的统一接口。所有审计存储后端
（文件、PostgreSQL、未来可能的 Elasticsearch 等）
都必须实现此接口。

审计事件的核心特征是：
- 不可变性：事件一旦写入不应被修改
- 可查询性：支持按字段过滤查询
- 持久性：事件需要持久化存储
"""

from abc import ABC, abstractmethod
from typing import Any


class AuditStoreBackend(ABC):
    """审计日志存储后端抽象基类。

    所有审计存储实现必须继承此类并实现所有抽象方法。
    当前实现：
    - PostgresAuditStore: 基于 PostgreSQL + JSONB，适合生产环境
    - FileAuditStore: 基于追加写入的 JSONL 文件，适合开发环境
    """

    @abstractmethod
    async def initialize(self) -> None:
        """初始化存储后端 —— 连接数据库、创建表/文件等。

        应在应用启动时调用，确保存储就绪后再开始记录审计事件。
        """
        ...

    @abstractmethod
    async def write(self, event: dict[str, Any]) -> None:
        """写入单条审计事件。

        Args:
            event: 审计事件字典，应至少包含 audit_event 和 timestamp 字段。
        """
        ...

    @abstractmethod
    async def write_batch(self, events: list[dict[str, Any]]) -> None:
        """批量写入多条审计事件 —— 比逐条调用 write() 更高效。

        Args:
            events: 审计事件字典列表。
        """
        ...

    @abstractmethod
    async def query(
        self,
        filters: dict[str, Any] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """查询审计事件，支持可选过滤和分页。

        Args:
            filters: 可选的字段过滤条件，如 {"session_id": "abc123"}。
            limit: 返回结果的最大数量。
            offset: 分页偏移量。

        Returns:
            匹配的审计事件列表，按时间倒序排列。
        """
        ...

    @abstractmethod
    async def close(self) -> None:
        """释放存储后端的资源 —— 关闭连接、刷新缓冲等。

        应在应用关闭时调用。
        """
        ...