"""内存会话存储后端 — 线程安全的纯内存实现。

适用于开发、测试和小规模部署场景。会话数据存储在进程内存中，
支持 TTL 过期机制。进程重启后数据丢失。
"""

import json
import threading
import time
from typing import Any

from src.memory.session_stores.base import SessionStoreBackend


class InMemorySessionStore(SessionStoreBackend):
    """线程安全的内存会话存储，支持 TTL（生存时间）过期机制。

    使用线程锁保护内部数据结构，保证并发访问安全。
    会话到期时惰性清理（在 get 和 list 操作时触发）。
    """

    def __init__(self):
        """初始化内存存储结构。

        创建线程锁和两个核心字典：
        - _data: 存储会话数据（session_id -> dict）
        - _expiry: 存储过期时间戳（session_id -> monotonic 时间）
        """
        self._lock = threading.Lock()  # 线程锁，保护数据结构的并发访问
        self._data: dict[str, dict[str, Any]] = {}  # 会话数据存储
        self._expiry: dict[str, float] = {}  # 会话过期时间映射

    async def initialize(self) -> None:
        """初始化操作（内存存储无需特殊初始化，空实现）。"""
        pass

    async def get(self, session_id: str) -> dict[str, Any] | None:
        """获取会话数据。

        获取前检查 TTL 过期：如果已过期则自动清理并返回 None。
        使用深拷贝返回数据，防止外部修改影响内部状态。

        参数:
            session_id: 会话唯一标识符

        返回:
            会话数据的深拷贝，不存在或已过期返回 None。
        """
        with self._lock:
            expiry = self._expiry.get(session_id)
            # 检查是否已过期
            if expiry and time.monotonic() > expiry:
                self._data.pop(session_id, None)  # 清理过期数据
                self._expiry.pop(session_id, None)  # 清理过期时间
                return None
            data = self._data.get(session_id)
            # 通过 JSON 序列化-反序列化实现深拷贝，避免外部修改影响内部数据
            return json.loads(json.dumps(data)) if data else None

    async def set(self, session_id: str, data: dict[str, Any], ttl_seconds: int | None = None) -> None:
        """存储会话数据并设置过期时间。

        参数:
            session_id: 会话唯一标识符
            data: 会话数据字典
            ttl_seconds: 过期时间（秒），None 表示无过期时间
        """
        with self._lock:
            # 深拷贝存储，隔离内外部数据
            self._data[session_id] = json.loads(json.dumps(data))
            if ttl_seconds:
                # 使用 monotonic 时间作为过期基准（不受系统时钟调整影响）
                self._expiry[session_id] = time.monotonic() + ttl_seconds

    async def delete(self, session_id: str) -> bool:
        """删除指定会话。

        参数:
            session_id: 要删除的会话 ID

        返回:
            True 表示会话存在且已删除，False 表示不存在。
        """
        with self._lock:
            self._expiry.pop(session_id, None)  # 清理过期记录
            return self._data.pop(session_id, None) is not None  # 返回是否成功删除

    async def exists(self, session_id: str) -> bool:
        """检查会话是否存在且未过期。

        通过调用 get 方法判断，get 内部已处理过期逻辑。

        参数:
            session_id: 会话 ID

        返回:
            True 表示存在且有效，False 表示不存在或已过期。
        """
        data = await self.get(session_id)
        return data is not None

    async def list_sessions(self, user_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """列出会话列表，可按用户筛选，并在此过程中清理过期会话。

        参数:
            user_id: 可选的用户 ID 过滤条件
            limit: 最大返回数量

        返回:
            会话数据字典列表（已按条件过滤和截断）。
        """
        with self._lock:
            now = time.monotonic()
            # 收集所有已过期的会话 ID
            expired = [sid for sid, exp in self._expiry.items() if now > exp]
            # 批量清理过期会话
            for sid in expired:
                self._data.pop(sid, None)
                self._expiry.pop(sid, None)

            sessions = list(self._data.values())
            # 按用户 ID 过滤
            if user_id:
                sessions = [s for s in sessions if s.get("user_id") == user_id]
            return sessions[:limit]  # 截断到指定数量

    async def close(self) -> None:
        """释放资源，清空所有内存数据。"""
        with self._lock:
            self._data.clear()  # 清空会话数据
            self._expiry.clear()  # 清空过期时间记录