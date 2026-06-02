"""MySQL 会话持久化存储后端 -- 基于 aiomysql 的异步实现。

固定使用 MySQL 数据库存储会话数据，不提供切换。
MySQL 未配置或连接失败时抛出明确异常，提示用户配置。
工具调用信息完整保留，不截取。
采用延迟初始化，连接池在首次使用时创建，避免事件循环冲突。
"""

import json
from typing import Any

import structlog

from src.memory.session_stores.base import SessionStoreBackend

logger = structlog.get_logger(__name__)

try:
    import aiomysql
except ImportError:
    aiomysql = None  # type: ignore[assignment]

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(64) DEFAULT NULL,
    title VARCHAR(512) DEFAULT '',
    status VARCHAR(32) DEFAULT 'active',
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL,
    messages JSON NOT NULL,
    metrics JSON NOT NULL,
    config_snapshot JSON NOT NULL
)
"""

_CREATE_INDEX_UPDATED_AT = """
CREATE INDEX idx_sessions_updated_at ON sessions (updated_at DESC)
"""

_CREATE_INDEX_USER_ID = """
CREATE INDEX idx_sessions_user_id ON sessions (user_id)
"""

_UPSERT_SQL = """
INSERT INTO sessions (session_id, user_id, title, status, created_at, updated_at, messages, metrics, config_snapshot)
VALUES (%(session_id)s, %(user_id)s, %(title)s, %(status)s, %(created_at)s, %(updated_at)s, %(messages)s, %(metrics)s, %(config_snapshot)s)
ON DUPLICATE KEY UPDATE
    user_id = %(user_id)s,
    title = %(title)s,
    status = %(status)s,
    updated_at = %(updated_at)s,
    messages = %(messages)s,
    metrics = %(metrics)s,
    config_snapshot = %(config_snapshot)s
"""

_SELECT_BY_ID_SQL = """
SELECT session_id, user_id, title, status, created_at, updated_at, messages, metrics, config_snapshot
FROM sessions
WHERE session_id = %s
"""

_DELETE_SQL = """
DELETE FROM sessions WHERE session_id = %s
"""

_EXISTS_SQL = """
SELECT 1 FROM sessions WHERE session_id = %s
"""

_LIST_SQL = """
SELECT session_id, user_id, title, status, created_at, updated_at
FROM sessions
ORDER BY updated_at DESC
LIMIT %s
"""

_LIST_BY_USER_SQL = """
SELECT session_id, user_id, title, status, created_at, updated_at
FROM sessions
WHERE user_id = %s
ORDER BY updated_at DESC
LIMIT %s
"""


class MySQLSessionStore(SessionStoreBackend):
    """基于 MySQL 的会话存储后端。

    使用 aiomysql 异步连接池，固定 MySQL 存储，不提供切换。
    MySQL 未配置或连接失败时抛出明确异常。
    工具调用信息完整保留，不截取。
    采用延迟初始化，连接池在首次使用时在当前事件循环中创建。
    """

    def __init__(
        self,
        host: str = "localhost",
        port: int = 3306,
        user: str = "root",
        password: str = "",
        database: str = "aiagent",
        pool_min_size: int = 2,
        pool_max_size: int = 10,
    ):
        """初始化 MySQL 会话存储。

        参数:
            host: MySQL 主机地址
            port: MySQL 端口
            user: MySQL 用户名
            password: MySQL 密码
            database: MySQL 数据库名
            pool_min_size: 连接池最小连接数
            pool_max_size: 连接池最大连接数
        """
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._database = database
        self._pool_min_size = pool_min_size
        self._pool_max_size = pool_max_size
        self._pool = None
        self._initialized = False

    async def _ensure_pool(self):
        """确保连接池已创建，延迟初始化。

        首次调用时在当前事件循环中创建连接池并建表，
        后续调用直接返回已有连接池。
        如果连接池已关闭（事件循环切换等），自动重建。
        """
        if self._pool is None or self._pool._closed:
            await self.initialize()
        return self._pool

    async def initialize(self) -> None:
        """初始化 MySQL 连接池并自动建表。

        连接失败时抛出异常，提示用户配置 MySQL。
        aiomysql 未安装时抛出 ImportError。
        """
        if aiomysql is None:
            raise ImportError(
                "aiomysql 未安装，请执行: pip install aiomysql"
            )

        try:
            self._pool = await aiomysql.create_pool(
                host=self._host,
                port=self._port,
                user=self._user,
                password=self._password,
                db=self._database,
                minsize=self._pool_min_size,
                maxsize=self._pool_max_size,
                charset="utf8mb4",
                autocommit=True,
            )
        except Exception as e:
            logger.error(
                "mysql_session_store.connection_failed",
                host=self._host,
                port=self._port,
                database=self._database,
                error=str(e),
            )
            raise RuntimeError(
                f"MySQL 连接失败，请检查 MySQL 配置。"
                f"请确保 config/default.yaml 中 tools.database 部分已正确配置，"
                f"且 MySQL 服务已启动。错误详情: {e}"
            ) from e

        async with self._pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(_CREATE_TABLE_SQL)
                try:
                    await cur.execute(_CREATE_INDEX_UPDATED_AT)
                except Exception as e:
                    if "Duplicate key name" not in str(e):
                        raise
                try:
                    await cur.execute(_CREATE_INDEX_USER_ID)
                except Exception as e:
                    if "Duplicate key name" not in str(e):
                        raise

        self._initialized = True
        logger.info(
            "mysql_session_store.initialized",
            host=self._host,
            database=self._database,
        )

    async def get(self, session_id: str) -> dict[str, Any] | None:
        """根据会话 ID 获取会话数据。

        参数:
            session_id: 会话唯一标识符

        返回:
            会话数据字典，不存在返回 None。
        """
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(_SELECT_BY_ID_SQL, (session_id,))
                row = await cur.fetchone()

        if row is None:
            return None

        return self._row_to_dict(row)

    async def set(self, session_id: str, data: dict[str, Any], ttl_seconds: int | None = None) -> None:
        """存储或更新会话数据（UPSERT）。

        参数:
            session_id: 会话唯一标识符
            data: 会话数据字典
            ttl_seconds: 忽略此参数，MySQL 存储不过期
        """
        pool = await self._ensure_pool()
        params = {
            "session_id": session_id,
            "user_id": data.get("user_id"),
            "title": data.get("title", ""),
            "status": data.get("status", "active"),
            "created_at": data.get("created_at", ""),
            "updated_at": data.get("updated_at", ""),
            "messages": json.dumps(data.get("messages", []), ensure_ascii=False),
            "metrics": json.dumps(data.get("metrics", {}), ensure_ascii=False),
            "config_snapshot": json.dumps(data.get("config_snapshot", {}), ensure_ascii=False),
        }

        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(_UPSERT_SQL, params)

    async def delete(self, session_id: str) -> bool:
        """删除指定会话。

        参数:
            session_id: 要删除的会话 ID

        返回:
            True 表示会话存在且已删除，False 表示会话不存在。
        """
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(_DELETE_SQL, (session_id,))
                return cur.rowcount > 0

    async def exists(self, session_id: str) -> bool:
        """检查会话是否存在。

        参数:
            session_id: 会话 ID

        返回:
            True 表示会话存在。
        """
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(_EXISTS_SQL, (session_id,))
                row = await cur.fetchone()
                return row is not None

    async def list_sessions(self, user_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """列出会话列表，可按用户筛选。

        参数:
            user_id: 可选的用户 ID 过滤条件
            limit: 最大返回数量，默认 100

        返回:
            会话数据字典列表，按更新时间倒序排列。
        """
        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                if user_id:
                    await cur.execute(_LIST_BY_USER_SQL, (user_id, limit))
                else:
                    await cur.execute(_LIST_SQL, (limit,))
                rows = await cur.fetchall()

        return [
            {
                "session_id": row[0],
                "user_id": row[1],
                "title": row[2],
                "status": row[3],
                "created_at": row[4],
                "updated_at": row[5],
            }
            for row in rows
        ]

    async def close(self) -> None:
        """关闭连接池，释放资源。"""
        if self._pool:
            self._pool.close()
            await self._pool.wait_closed()
            self._pool = None
            self._initialized = False
            logger.info("mysql_session_store.closed")

    @staticmethod
    def _row_to_dict(row: tuple) -> dict[str, Any]:
        """将数据库行记录转换为会话数据字典。

        参数:
            row: 数据库查询返回的行记录

        返回:
            会话数据字典。
        """
        messages_raw = row[6]
        metrics_raw = row[7]
        config_snapshot_raw = row[8]

        messages = json.loads(messages_raw) if isinstance(messages_raw, str) else messages_raw
        metrics = json.loads(metrics_raw) if isinstance(metrics_raw, str) else metrics_raw
        config_snapshot = json.loads(config_snapshot_raw) if isinstance(config_snapshot_raw, str) else config_snapshot_raw

        return {
            "session_id": row[0],
            "user_id": row[1],
            "title": row[2],
            "status": row[3],
            "created_at": row[4],
            "updated_at": row[5],
            "messages": messages,
            "metrics": metrics,
            "config_snapshot": config_snapshot,
        }
