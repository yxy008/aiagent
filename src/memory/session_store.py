"""会话存储 -- 委托给 MySQL 后端进行持久化。

采用策略模式，SessionStore 是外观类，实际存储操作委托给 SessionStoreBackend 实现。
固定使用 MySQL 数据库存储，MySQL 未配置时提醒用户配置。
支持异步运行时，能在不同 asyncio 事件循环上下文中正确工作。
"""

import asyncio
import concurrent.futures
import json
import threading
from typing import Any

import structlog

from src.agent.state import Message, SessionState
from src.memory.session_stores.base import SessionStoreBackend
from src.memory.session_stores.database_store import MySQLSessionStore

logger = structlog.get_logger(__name__)


_backend: SessionStoreBackend | None = None
_backend_lock = threading.Lock()


def init_session_backend(backend: SessionStoreBackend) -> None:
    """设置会话存储后端。必须在首次使用 SessionStore 前调用。

    参数:
        backend: 实现了 SessionStoreBackend 接口的后端实例
    """
    global _backend
    with _backend_lock:
        _backend = backend


def _get_backend() -> SessionStoreBackend:
    """获取当前存储后端实例。如果未显式初始化，默认使用 MySQL 存储。

    MySQL 未配置时抛出明确异常，提示用户配置。

    返回:
        当前激活的 SessionStoreBackend 实例。
    """
    global _backend
    if _backend is None:
        _backend = _create_mysql_backend()
    return _backend


def _create_mysql_backend() -> MySQLSessionStore:
    """从项目配置创建 MySQL 会话存储后端。

    读取 config/default.yaml 中的 tools.database 配置，
    如果 MySQL 未配置或连接失败，抛出明确异常。

    返回:
        已初始化的 MySQLSessionStore 实例。
    """
    try:
        from src.config.settings import Settings
        settings = Settings()
        mysql_config = {
            "host": settings.get("tools.database.mysql_host", "localhost"),
            "port": settings.get("tools.database.mysql_port", 3306),
            "user": settings.get("tools.database.mysql_user", "root"),
            "password": settings.get("tools.database.mysql_password", ""),
            "database": settings.get("tools.database.mysql_database", "aiagent"),
        }
    except Exception:
        mysql_config = {
            "host": "localhost",
            "port": 3306,
            "user": "root",
            "password": "",
            "database": "aiagent",
        }

    store = MySQLSessionStore(**mysql_config)

    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(asyncio.run, store.initialize()).result(timeout=10)
        else:
            asyncio.run(store.initialize())
    except ImportError:
        raise ImportError(
            "aiomysql 未安装，会话持久化需要 MySQL 支持。"
            "请执行: pip install aiomysql"
        )
    except RuntimeError as e:
        if "MySQL 连接失败" in str(e):
            raise
        raise RuntimeError(
            "MySQL 连接失败，请检查 MySQL 配置。"
            "请确保 config/default.yaml 中 tools.database 部分已正确配置，"
            "且 MySQL 服务已启动。"
        ) from e
    except Exception as e:
        raise RuntimeError(
            f"MySQL 连接失败，请检查 MySQL 配置。"
            f"请确保 config/default.yaml 中 tools.database 部分已正确配置，"
            f"且 MySQL 服务已启动。错误详情: {e}"
        ) from e

    logger.info("session_store.mysql_backend_ready", host=mysql_config["host"], database=mysql_config["database"])
    return store


class SessionStore:
    """会话管理外观类 — 将持久化操作委托给可插拔后端。

    对外 API 保持稳定，不关心底层存储实现。
    会话在存储后端中以字典形式存储，在 SessionStore 中与 SessionState 相互转换。

    支持异步事件循环的存在/不存在两种情况，自动选择合适的 asyncio 调用方式。
    """

    def create(self, user_id: str | None = None) -> SessionState:
        """创建新会话并持久化。

        参数:
            user_id: 关联的用户 ID，可选

        返回:
            新创建的 SessionState 实例。
        """
        session = SessionState(user_id=user_id)  # 创建会话状态对象
        backend = _get_backend()
        # 异步持久化：使用 create_task 不阻塞当前调用
        asyncio.create_task(backend.set(
            session.session_id,
            session.to_dict(),
        ))
        return session

    def get(self, session_id: str) -> SessionState | None:
        """根据会话 ID 获取会话。

        支持在已运行的事件循环中安全调用。
        在 async 上下文中使用新线程+新事件循环避免死锁，
        在同步上下文中直接使用 asyncio.run。

        参数:
            session_id: 会话唯一标识符

        返回:
            SessionState 实例，如果会话不存在则返回 None。
        """
        backend = _get_backend()
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(
                        asyncio.run, backend.get(session_id)
                    )
                    data = future.result(timeout=5)
            else:
                data = asyncio.run(backend.get(session_id))
        except RuntimeError:
            data = asyncio.run(backend.get(session_id))
        except (TimeoutError, concurrent.futures.TimeoutError):
            return None

        if data is None:
            return None
        return _dict_to_session(data)

    def get_or_create(self, session_id: str | None) -> SessionState:
        """获取现有会话，如果不存在则创建新会话。

        参数:
            session_id: 会话 ID，如果为 None 则直接创建新会话

        返回:
            已存在的 SessionState 或新创建的 SessionState。
        """
        if session_id:
            session = self.get(session_id)
            if session:
                return session  # 找到已有会话
        return self.create()  # 未找到或未提供 ID，创建新会话

    def save(self, session: SessionState) -> None:
        """异步保存会话（非阻塞）。

        参数:
            session: 要持久化的 SessionState 实例。
        """
        backend = _get_backend()
        try:
            # 优先使用 create_task 进行非阻塞保存
            asyncio.create_task(backend.set(
                session.session_id,
                session.to_dict(),
            ))
        except RuntimeError:
            asyncio.run(backend.set(
                session.session_id,
                session.to_dict(),
            ))

    def save_sync(self, session: SessionState) -> None:
        """同步保存会话 — 用于 create_task 无法运行的高优先级上下文。

        确保在需要立即持久化的场景（如关键消息写入）中可靠保存。

        参数:
            session: 要持久化的 SessionState 实例。
        """
        backend = _get_backend()
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # 事件循环运行中：跨线程安全保存
                import concurrent.futures
                future = asyncio.run_coroutine_threadsafe(
                    backend.set(session.session_id, session.to_dict()),
                    loop,
                )
                future.result(timeout=5)
            else:
                asyncio.run(backend.set(session.session_id, session.to_dict()))
        except RuntimeError:
            asyncio.run(backend.set(session.session_id, session.to_dict()))

    def delete(self, session_id: str) -> bool:
        """删除指定会话。

        支持在已运行的事件循环中安全调用。

        参数:
            session_id: 要删除的会话 ID

        返回:
            删除成功返回 True，失败返回 False。
        """
        backend = _get_backend()
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(asyncio.run, backend.delete(session_id))
                    return future.result(timeout=5)
            else:
                return asyncio.run(backend.delete(session_id))
        except RuntimeError:
            return False
        except (TimeoutError, concurrent.futures.TimeoutError):
            return False

    def to_messages_list(self, session: SessionState) -> list[dict[str, Any]]:
        """将会话中的所有消息导出为 LLM 兼容的字典列表。

        参数:
            session: 会话状态对象

        返回:
            消息字典列表，用于发送给 LLM。
        """
        return [m.to_dict() for m in session.messages]  # 逐条转为 dict

    def add_message(self, session: SessionState, message: Message) -> None:
        """向会话追加一条消息并同步保存。

        参数:
            session: 目标会话
            message: 要添加的 Message 对象
        """
        session.messages.append(message)  # 追加到内存中的消息列表
        self.save_sync(session)  # 同步持久化确保数据不丢失

    def list_sessions(self, user_id: str | None = None) -> list[dict[str, Any]]:
        """列出会话列表，可按用户筛选。

        支持在已运行的事件循环中安全调用。

        参数:
            user_id: 可选，按用户 ID 筛选会话

        返回:
            会话信息字典列表，最多返回 100 条。
        """
        backend = _get_backend()
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(
                        asyncio.run, backend.list_sessions(user_id=user_id, limit=100)
                    )
                    return future.result(timeout=5)
            else:
                return asyncio.run(backend.list_sessions(user_id=user_id, limit=100))
        except RuntimeError:
            return []
        except (TimeoutError, concurrent.futures.TimeoutError):
            return []


    async def alist_sessions(self, user_id: str | None = None) -> list[dict[str, Any]]:
        """异步列出会话列表，可按用户筛选。

        直接 await 后端异步方法，避免 asyncio.run() 导致的事件循环关闭问题。
        适用于 FastAPI 等已有运行中事件循环的异步上下文。

        参数:
            user_id: 可选，按用户 ID 筛选会话

        返回:
            会话信息字典列表，最多返回 100 条。
        """
        backend = _get_backend()
        try:
            return await backend.list_sessions(user_id=user_id, limit=100)
        except Exception:
            return []

    async def acreate(self, user_id: str | None = None) -> SessionState:
        """异步创建新会话并持久化。

        直接 await 后端异步方法，适用于异步上下文。

        参数:
            user_id: 关联的用户 ID，可选

        返回:
            新创建的 SessionState 实例。
        """
        session = SessionState(user_id=user_id)
        backend = _get_backend()
        await backend.set(session.session_id, session.to_dict())
        return session

    async def aget_or_create(self, session_id: str | None) -> SessionState:
        """异步获取现有会话，如果不存在则创建新会话。

        直接 await 后端异步方法，适用于异步上下文。

        参数:
            session_id: 会话 ID，如果为 None 则直接创建新会话

        返回:
            已存在的 SessionState 或新创建的 SessionState。
        """
        if session_id:
            session = await self.aget(session_id)
            if session:
                return session
        return await self.acreate()

    async def asave(self, session: SessionState) -> None:
        """异步保存会话。

        直接 await 后端异步方法，适用于异步上下文。

        参数:
            session: 要持久化的 SessionState 实例。
        """
        backend = _get_backend()
        await backend.set(session.session_id, session.to_dict())

    async def aget(self, session_id: str) -> SessionState | None:
        """异步获取会话。

        直接 await 后端异步方法，适用于异步上下文。

        参数:
            session_id: 会话唯一标识符

        返回:
            SessionState 实例，如果会话不存在则返回 None。
        """
        backend = _get_backend()
        try:
            data = await backend.get(session_id)
        except Exception:
            return None

        if data is None:
            return None
        return _dict_to_session(data)

    async def adelete(self, session_id: str) -> bool:
        """异步删除指定会话。

        直接 await 后端异步方法，适用于异步上下文。

        参数:
            session_id: 要删除的会话 ID

        返回:
            删除成功返回 True，失败返回 False。
        """
        backend = _get_backend()
        try:
            return await backend.delete(session_id)
        except Exception:
            return False


def _dict_to_session(data: dict[str, Any]) -> SessionState:
    """从字典重建 SessionState 对象。

    将存储后端返回的原始字典反序列化为完整的 SessionState，
    包括重建嵌套的 Message 对象列表。

    参数:
        data: 从存储后端获取的会话字典

    返回:
        重建的 SessionState 实例。
    """
    session = SessionState(
        session_id=data.get("session_id", ""),
        user_id=data.get("user_id"),
        created_at=data.get("created_at", ""),
        updated_at=data.get("updated_at", ""),
        status=data.get("status", "active"),
        title=data.get("title", ""),
        metrics=data.get("metrics", {}),
        config_snapshot=data.get("config_snapshot", {}),
    )
    # 逐条重建消息
    for msg_data in data.get("messages", []):
        session.messages.append(Message(
            role=msg_data.get("role", ""),
            content=msg_data.get("content"),
            tool_calls=msg_data.get("tool_calls"),
            tool_call_id=msg_data.get("tool_call_id"),
            message_id=msg_data.get("message_id"),
            timestamp=msg_data.get("timestamp", ""),
            rounds=msg_data.get("rounds"),
            system_prompt=msg_data.get("system_prompt"),
        ))
    return session