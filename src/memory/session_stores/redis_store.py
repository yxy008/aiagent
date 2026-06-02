"""Redis 会话存储后端 — 基于 Redis 的分布式会话持久化。

使用 Redis 作为会话存储后端，支持集群部署下多进程/多服务器共享会话。
会话数据以 JSON 格式序列化存储，支持可配置的 TTL 过期时间。
"""

import json
from typing import Any

import structlog

from src.memory.session_stores.base import SessionStoreBackend

logger = structlog.get_logger(__name__)  # 结构化日志记录器


class RedisSessionStore(SessionStoreBackend):
    """基于 Redis 的会话存储后端。

    会话数据序列化为 JSON 存储，支持可配置的 TTL（生存时间）。
    使用 redis.asyncio 进行异步操作，适合高并发场景。
    """

    def __init__(
        self,
        redis_url: str = "redis://localhost:6379/0",  # Redis 连接 URL
        key_prefix: str = "aiagent:session:",  # Redis 键前缀，避免键名冲突
        default_ttl: int = 3600,  # 默认会话过期时间（秒），1 小时
    ):
        """初始化 Redis 会话存储。

        参数:
            redis_url: Redis 服务器连接 URL，格式为 redis://host:port/db
            key_prefix: 会话键的前缀，用于命名空间隔离
            default_ttl: 默认的会话过期时间（秒），用于未显式指定 TTL 时
        """
        self.redis_url = redis_url
        self.key_prefix = key_prefix
        self.default_ttl = default_ttl
        self._client = None  # Redis 异步客户端实例，initialize() 后赋值

    async def initialize(self) -> None:
        """初始化 Redis 连接。

        尝试连接 Redis 服务器并验证连接状态（ping）。
        如果 redis 库未安装或连接失败，记录日志并抛出异常。
        """
        try:
            import redis.asyncio as aioredis  # 延迟导入，避免 redis 未安装时崩溃
            # 创建异步 Redis 客户端，不解码响应（保持二进制以便 JSON 处理）
            self._client = aioredis.from_url(
                self.redis_url,
                decode_responses=False,
            )
            await self._client.ping()  # 验证连接可用性
            logger.info("redis.connected", url=self.redis_url)
        except ImportError:
            logger.warning("redis.not_installed", message="pip install redis")
            raise  # 重新抛出，通知调用方 redis 未安装
        except Exception as e:
            logger.warning("redis.connection_failed", error=str(e))
            raise  # 重新抛出，通知调用方连接失败

    def _key(self, session_id: str) -> str:
        """生成 Redis 存储键名。

        参数:
            session_id: 会话 ID

        返回:
            带前缀的完整 Redis 键名，如 "aiagent:session:abc123"。
        """
        return f"{self.key_prefix}{session_id}"

    async def get(self, session_id: str) -> dict[str, Any] | None:
        """从 Redis 获取会话数据。

        参数:
            session_id: 会话 ID

        返回:
            反序列化的会话数据字典，不存在返回 None。
            如果 Redis 未连接，返回 None。
        """
        if not self._client:
            return None  # 未初始化时安全返回
        raw = await self._client.get(self._key(session_id))
        if raw is None:
            return None  # 键不存在
        return json.loads(raw.decode("utf-8"))  # JSON 反序列化

    async def set(self, session_id: str, data: dict[str, Any], ttl_seconds: int | None = None) -> None:
        """将会话数据存储到 Redis，并设置过期时间。

        使用 SETEX 命令原子性地设置值和过期时间。

        参数:
            session_id: 会话 ID
            data: 会话数据字典
            ttl_seconds: 过期时间（秒），None 时使用 default_ttl
        """
        if not self._client:
            return  # 未连接时安全跳过
        ttl = ttl_seconds or self.default_ttl  # 未指定 TTL 时使用默认值
        await self._client.setex(
            self._key(session_id),
            ttl,
            json.dumps(data, ensure_ascii=False).encode("utf-8"),  # JSON 序列化，保留中文
        )

    async def delete(self, session_id: str) -> bool:
        """从 Redis 删除指定会话。

        参数:
            session_id: 要删除的会话 ID

        返回:
            True 表示键存在且已删除，False 表示键不存在。
        """
        if not self._client:
            return False
        result = await self._client.delete(self._key(session_id))
        return result > 0  # Redis DELETE 返回删除的键数量，> 0 表示成功删除

    async def exists(self, session_id: str) -> bool:
        """检查会话是否存在于 Redis 中。

        参数:
            session_id: 会话 ID

        返回:
            True 表示存在，False 表示不存在或 Redis 未连接。
        """
        if not self._client:
            return False
        return await self._client.exists(self._key(session_id)) > 0

    async def list_sessions(self, user_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """列出 Redis 中的会话列表。

        使用 SCAN 命令遍历所有会话键（避免 KEYS 阻塞问题），
        支持按用户 ID 过滤。

        参数:
            user_id: 可选，按用户 ID 过滤
            limit: 最大返回数量

        返回:
            会话数据字典列表。
        """
        if not self._client:
            return []
        pattern = f"{self.key_prefix}*"  # 匹配所有会话键
        sessions = []
        cursor = 0
        # 使用 SCAN 命令游标式遍历，避免大键空间时的阻塞
        while True:
            cursor, keys = await self._client.scan(cursor, match=pattern, count=50)
            for key in keys:
                raw = await self._client.get(key)
                if raw:
                    data = json.loads(raw.decode("utf-8"))
                    # 按用户 ID 过滤
                    if user_id is None or data.get("user_id") == user_id:
                        sessions.append(data)
                        if len(sessions) >= limit:
                            break  # 达到数量限制，跳出内层循环
            # 游标归零表示遍历结束，或已收集够指定数量
            if cursor == 0 or len(sessions) >= limit:
                break
        return sessions

    async def close(self) -> None:
        """关闭 Redis 连接，释放网络资源。

        应在应用关闭时调用，确保连接正确释放。
        """
        if self._client:
            await self._client.close()
            self._client = None  # 重置客户端引用
            logger.info("redis.closed")