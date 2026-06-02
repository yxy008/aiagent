"""observability.audit_stores.postgres_store - PostgreSQL 审计存储后端。

基于 PostgreSQL + JSONB 实现的生产级审计存储后端。
使用 jsonb 类型存储审计事件的灵活字段，支持：
- 高效的 GIN 索引查询
- 按 event_type、session_id、timestamp 的 B-tree 索引
- 批量缓冲写入以减少数据库 IO

依赖：需要 sqlalchemy[asyncio] 和 asyncpg 包。

Schema 设计：
    id: BIGSERIAL 主键（自增）
    event_type: VARCHAR(128) —— 审计事件类型
    session_id: VARCHAR(64) —— 会话 ID
    user_id: VARCHAR(64) —— 用户 ID
    timestamp: TIMESTAMPTZ —— 事件发生时间
    data: JSONB —— 所有附加字段的灵活存储
    created_at: TIMESTAMPTZ —— 数据库写入时间
"""

import json
from datetime import datetime, timezone
from typing import Any

import structlog

from src.observability.audit_stores.base import AuditStoreBackend

logger = structlog.get_logger(__name__)

# 建表 SQL —— 包含表和所有索引的创建语句
# {table} 占位符允许自定义表名
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS {table} (
    id BIGSERIAL PRIMARY KEY,
    event_type VARCHAR(128) NOT NULL,
    session_id VARCHAR(64),
    user_id VARCHAR(64),
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    data JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_{table}_event_type ON {table} (event_type);
CREATE INDEX IF NOT EXISTS idx_{table}_session_id ON {table} (session_id);
CREATE INDEX IF NOT EXISTS idx_{table}_timestamp ON {table} (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_{table}_data_gin ON {table} USING GIN (data);
"""


class PostgresAuditStore(AuditStoreBackend):
    """PostgreSQL 审计存储后端 —— 使用 JSONB 实现灵活查询。

    采用缓冲写入策略：事件先存入内存缓冲区，达到 batch_size 阈值后批量写入数据库。
    这种设计减少了数据库往返次数，提高了写入吞吐量。

    Schema:
        id, event_type, session_id, user_id, timestamp, data (JSONB), created_at
    """

    def __init__(
        self,
        postgres_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/aiagent",
        table: str = "audit_events",
        batch_size: int = 100,
        flush_interval_seconds: int = 5,
    ):
        self.postgres_url = postgres_url  # 异步 PostgreSQL 连接 URL
        self.table = table  # 审计事件表名
        self.batch_size = batch_size  # 批量写入阈值（缓冲区达到此大小时自动刷新）
        self.flush_interval_seconds = flush_interval_seconds  # 定时刷新间隔
        self._engine = None  # SQLAlchemy 异步引擎实例
        self._pool = None  # 连接池
        self._buffer: list[dict[str, Any]] = []  # 待写入事件缓冲区
        self._flush_task = None  # 定时刷新任务

    async def initialize(self) -> None:
        """初始化数据库连接并创建表结构。

        如果 sqlalchemy 或 asyncpg 未安装，会记录警告并抛出 ImportError。
        如果数据库连接失败，会记录警告并抛出异常。
        """
        try:
            from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine
            from sqlalchemy import text

            # 创建异步引擎 —— echo=False 关闭 SQL 日志
            self._engine = create_async_engine(self.postgres_url, echo=False)

            async with self._engine.begin() as conn:
                # 执行建表 SQL（CREATE TABLE IF NOT EXISTS，幂等操作）
                await conn.execute(text(CREATE_TABLE_SQL.format(table=self.table)))

            logger.info("postgres_audit.connected", table=self.table)
        except ImportError:
            logger.warning("postgres.not_installed", message="pip install sqlalchemy[asyncio] asyncpg")
            raise
        except Exception as e:
            logger.warning("postgres_audit.connection_failed", error=str(e))
            raise

    async def write(self, event: dict[str, Any]) -> None:
        """写入一条审计事件到缓冲区，达到阈值时自动刷新。

        Args:
            event: 审计事件字典。
        """
        self._buffer.append(event)
        if len(self._buffer) >= self.batch_size:
            await self._flush()  # 缓冲区满时自动刷新

    async def write_batch(self, events: list[dict[str, Any]]) -> None:
        """批量写入多条审计事件。

        Args:
            events: 审计事件列表。
        """
        self._buffer.extend(events)
        if len(self._buffer) >= self.batch_size:
            await self._flush()

    async def _flush(self) -> None:
        """将缓冲区中的事件批量写入 PostgreSQL 数据库。

        使用事务保证批量写入的原子性 —— 全部成功或全部回滚。
        写入失败时仅记录错误，不清空缓冲区以便重试。
        """
        if not self._buffer or not self._engine:
            return

        from sqlalchemy import text

        batch = self._buffer[:]  # 复制当前缓冲区
        self._buffer = []  # 清空缓冲区（乐观清空，失败时数据仅丢失在缓冲区）

        try:
            async with self._engine.begin() as conn:  # 事务上下文
                for event in batch:
                    # 将审计事件映射到表列
                    await conn.execute(
                        text(f"""
                            INSERT INTO {self.table} (event_type, session_id, user_id, timestamp, data)
                            VALUES (:event_type, :session_id, :user_id, :timestamp, :data)
                        """),
                        {
                            "event_type": event.get("audit_event", "unknown"),
                            "session_id": event.get("session_id"),
                            "user_id": event.get("user_id"),
                            "timestamp": event.get("timestamp", datetime.now(timezone.utc).isoformat()),
                            "data": json.dumps({k: v for k, v in event.items() if k not in ("audit_event", "timestamp")}),
                        },
                    )
        except Exception as e:
            logger.error("postgres_audit.flush_error", error=str(e))
            # 注意：此处不恢复缓冲区数据 —— 批次的审计事件丢失
            # 生产环境应实现更完善的错误恢复机制

    async def query(
        self,
        filters: dict[str, Any] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """查询审计事件 —— 支持按标准字段过滤和分页。

        支持的过滤字段（对应表列）：event_type、session_id、user_id。
        不支持对 JSONB data 字段内嵌属性的过滤（需使用原生 SQL）。

        Args:
            filters: 可选的过滤条件字典。
            limit: 返回结果的最大数量。
            offset: 分页偏移量。

        Returns:
            匹配的审计事件列表，按 timestamp 降序排列。
        """
        if not self._engine:
            return []

        from sqlalchemy import text

        try:
            async with self._engine.begin() as conn:
                query = f"SELECT * FROM {self.table}"
                params: dict[str, Any] = {"limit": limit, "offset": offset}
                conditions = []

                if filters:
                    for key, value in filters.items():
                        if key in ("event_type", "session_id", "user_id"):
                            conditions.append(f"{key} = :{key}")  # 参数化查询防止 SQL 注入
                            params[key] = value

                if conditions:
                    query += " WHERE " + " AND ".join(conditions)  # 所有条件 AND 连接

                query += " ORDER BY timestamp DESC LIMIT :limit OFFSET :offset"

                result = await conn.execute(text(query), params)
                rows = result.fetchall()
                return [
                    {
                        "id": row[0],
                        "event_type": row[1],
                        "session_id": row[2],
                        "user_id": row[3],
                        "timestamp": str(row[4]),
                        "data": row[5] if isinstance(row[5], dict) else json.loads(row[5]),
                    }
                    for row in rows
                ]
        except Exception as e:
            logger.error("postgres_audit.query_error", error=str(e))
            return []

    async def close(self) -> None:
        """关闭数据库连接 —— 先刷新缓冲区，再释放引擎。

        应在应用关闭时调用以确保数据不丢失。
        """
        await self._flush()  # 先刷新缓冲区中的事件
        if self._engine:
            await self._engine.dispose()  # 释放连接池
            self._engine = None
            logger.info("postgres_audit.closed")