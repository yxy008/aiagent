"""会话存储后端抽象基类 — 可插拔会话持久化接口（Redis、内存等）。

定义了所有会话存储后端必须实现的统一接口，使 SessionStore 可以
透明切换不同的存储实现。
"""

from abc import ABC, abstractmethod
from typing import Any


class SessionStoreBackend(ABC):
    """会话存储后端抽象基类。

    所有会话存储实现（RedisSessionStore、InMemorySessionStore 等）必须继承此类
    并实现所有抽象方法。采用异步接口设计以支持网络存储后端。
    """

    @abstractmethod
    async def initialize(self) -> None:
        """初始化并连接到后端。

        用于建立连接、创建索引等一次性初始化操作。
        应在存储操作之前调用。
        """
        ...

    @abstractmethod
    async def get(self, session_id: str) -> dict[str, Any] | None:
        """根据会话 ID 获取会话数据。

        参数:
            session_id: 会话唯一标识符

        返回:
            会话数据字典，如果会话不存在则返回 None。
        """
        ...

    @abstractmethod
    async def set(self, session_id: str, data: dict[str, Any], ttl_seconds: int | None = None) -> None:
        """存储会话数据，支持设置过期时间。

        参数:
            session_id: 会话唯一标识符
            data: 会话数据字典（会被序列化为 JSON）
            ttl_seconds: 生存时间（秒），超时后自动删除。None 表示永不过期。
        """
        ...

    @abstractmethod
    async def delete(self, session_id: str) -> bool:
        """删除指定会话。

        参数:
            session_id: 要删除的会话 ID

        返回:
            True 表示会话存在且已删除，False 表示会话不存在。
        """
        ...

    @abstractmethod
    async def exists(self, session_id: str) -> bool:
        """检查会话是否存在。

        参数:
            session_id: 会话 ID

        返回:
            True 表示会话存在且未过期，False 表示不存在。
        """
        ...

    @abstractmethod
    async def list_sessions(self, user_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """列出会话列表，可按用户筛选。

        参数:
            user_id: 可选的用户 ID 过滤条件
            limit: 最大返回数量，默认 100

        返回:
            会话数据字典列表。
        """
        ...

    @abstractmethod
    async def close(self) -> None:
        """释放后端资源（关闭连接、清理缓存等）。

        应在应用关闭时调用。
        """
        ...