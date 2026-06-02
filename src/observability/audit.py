"""observability.audit - 审计日志模块（桥接层）。

本模块提供统一的审计日志接口，将审计事件委托给可插拔的后端存储。
支持文件存储（FileAuditStore）和 PostgreSQL 存储（PostgresAuditStore）。

审计事件是不可变的 —— 一旦写入，不应被修改或删除。
这是合规性和安全审计的核心需求。

主要功能：
- AuditLogger: 审计日志写入器，支持异步写入和查询
- audit_event(): 便捷函数，用于快速记录审计事件
- init_audit_backend(): 在启动时设置审计存储后端
"""

import os
from datetime import datetime, timezone
from typing import Any

import structlog

from src.observability.audit_stores.base import AuditStoreBackend
from src.observability.audit_stores.file_store import FileAuditStore

logger = structlog.get_logger(__name__)

# 审计日志文件路径 —— 可通过环境变量 AUDIT_LOG_PATH 配置
AUDIT_LOG_PATH = os.getenv("AUDIT_LOG_PATH", "")

# 模块级后端实例 —— 在应用启动时通过 init_audit_backend() 初始化
_backend: AuditStoreBackend | None = None


def init_audit_backend(backend: AuditStoreBackend) -> None:
    """设置审计存储后端 —— 在应用启动时调用一次。

    Args:
        backend: 审计存储后端实例，如 PostgresAuditStore 或 FileAuditStore。
    """
    global _backend
    _backend = backend


def _get_backend() -> AuditStoreBackend:
    """获取当前审计存储后端，未初始化时自动创建默认的 FileAuditStore。

    Returns:
        审计存储后端实例。
    """
    global _backend
    if _backend is None:
        # 默认使用文件审计存储
        _backend = FileAuditStore(
            file_path=AUDIT_LOG_PATH or "logs/audit.jsonl"
        )
    return _backend


class AuditLogger:
    """审计日志写入器 —— 通过可插拔后端存储结构化、不可变的审计事件。

    每次写入审计事件时：
    1. 同时通过 structlog 输出（即时可见性）
    2. 异步写入后端存储（fire-and-forget 模式，不阻塞主流程）
    """

    def log(self, event_type: str, **fields: Any) -> None:
        """记录一条审计事件。

        Args:
            event_type: 事件类型标识，如 "user.login", "agent.tool_call"。
            **fields: 事件的附加字段，如 session_id、user_id、ip_address 等。
        """
        # 构建审计事件字典，自动添加时间戳
        event = {
            "audit_event": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **fields,
        }

        # 同时通过 structlog 输出，方便即时查看和日志聚合
        logger.info("audit", **event)

        # 异步写入后端存储（fire-and-forget 模式以保证性能）
        import asyncio
        backend = _get_backend()
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # 已有运行中的事件循环 —— 创建协程任务
                asyncio.create_task(backend.write(event))
            else:
                # 无运行中的事件循环 —— 直接运行（同步环境）
                asyncio.run(backend.write(event))
        except RuntimeError:
            # 无法获取事件循环（非异步上下文）—— 直接运行
            asyncio.run(backend.write(event))

    async def query(
        self,
        filters: dict[str, Any] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """查询审计事件。

        Args:
            filters: 可选的过滤条件字典，如 {"event_type": "user.login"}。
            limit: 返回结果的最大数量。
            offset: 分页偏移量。

        Returns:
            匹配的审计事件列表。
        """
        backend = _get_backend()
        return await backend.query(filters=filters, limit=limit, offset=offset)

    async def flush(self) -> None:
        """刷新缓存中的审计事件到存储 —— 用于优雅关闭。

        调用后端存储的 _flush() 方法（如果存在），
        确保缓存中的事件被持久化。
        """
        backend = _get_backend()
        if hasattr(backend, '_flush'):
            await backend._flush()


# 全局审计日志器单例
_audit_logger = AuditLogger()


def get_audit_logger() -> AuditLogger:
    """获取全局 AuditLogger 单例实例。

    Returns:
        模块级全局 AuditLogger 实例。
    """
    return _audit_logger


def audit_event(event_type: str, **fields: Any) -> None:
    """便捷函数：快速记录一条审计事件。

    等价于 get_audit_logger().log(event_type, **fields)。

    Args:
        event_type: 事件类型标识。
        **fields: 事件的附加字段。
    """
    _audit_logger.log(event_type, **fields)