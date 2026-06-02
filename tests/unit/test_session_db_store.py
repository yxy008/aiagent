"""会话 MySQL 数据库持久化测试用例。

TDD Green 阶段：MySQLSessionStore 实现后全部通过。
使用 aiomysql cursor 模式（async with conn.cursor() as cur）。

测试覆盖：
1. 初始化建表
2. 写入和读取
3. UPSERT 更新
4. 删除
5. 列表查询
6. 工具调用信息完整保留
7. 连接失败提示
8. 获取会话
9. 检查会话是否存在
10. 延迟初始化
"""

import json
import os
import sys
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from src.memory.session_stores.database_store import MySQLSessionStore
from src.agent.state import SessionState, Message


def _make_store() -> MySQLSessionStore:
    """创建测试用的 MySQLSessionStore 实例。"""
    return MySQLSessionStore(
        host="localhost",
        port=3306,
        user="root",
        password="",
        database="aiagent_test",
    )


def _make_mock_cursor() -> MagicMock:
    """创建模拟的 aiomysql cursor 对象。"""
    return MagicMock()


def _make_mock_conn(cursor: MagicMock) -> AsyncMock:
    """创建模拟的 MySQL 连接对象，cursor() 返回模拟游标。"""
    mock_conn = AsyncMock()
    mock_conn.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_conn.__aexit__ = AsyncMock(return_value=False)

    mock_cursor_ctx = MagicMock()
    mock_cursor_ctx.__aenter__ = AsyncMock(return_value=cursor)
    mock_cursor_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_conn.cursor = MagicMock(return_value=mock_cursor_ctx)

    return mock_conn


def _setup_pool_acquire(store: MySQLSessionStore, mock_conn: AsyncMock) -> None:
    """设置 store._pool 的 acquire 方法返回模拟连接。"""
    store._pool = AsyncMock()
    store._pool._closed = False
    mock_pool_ctx = MagicMock()
    mock_pool_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_pool_ctx.__aexit__ = AsyncMock(return_value=False)
    store._pool.acquire = MagicMock(return_value=mock_pool_ctx)


# ========== 测试1: 初始化建表 ==========

@pytest.mark.asyncio
async def test_mysql_store_initialize():
    """测试初始化时自动建表。"""
    store = _make_store()
    mock_pool = AsyncMock()
    mock_pool._closed = False

    mock_cursor = _make_mock_cursor()
    mock_cursor.execute = AsyncMock()
    mock_cursor.fetchone = AsyncMock(return_value=None)
    mock_cursor.fetchall = AsyncMock(return_value=[])
    mock_conn = _make_mock_conn(mock_cursor)

    mock_pool_ctx = MagicMock()
    mock_pool_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_pool_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire = MagicMock(return_value=mock_pool_ctx)

    with patch("src.memory.session_stores.database_store.aiomysql") as mock_aiomysql:
        mock_aiomysql.create_pool = AsyncMock(return_value=mock_pool)
        await store.initialize()

        mock_aiomysql.create_pool.assert_called_once()
        assert mock_cursor.execute.call_count >= 1
        create_sql = mock_cursor.execute.call_args_list[0][0][0]
        assert "CREATE TABLE IF NOT EXISTS sessions" in create_sql


# ========== 测试2: 写入和读取 ==========

@pytest.mark.asyncio
async def test_mysql_store_set_and_get():
    """测试写入会话数据后能正确读取。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()
    mock_cursor.execute = AsyncMock()
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    session_data = {
        "session_id": "test-session-001",
        "user_id": "user1",
        "title": "测试会话",
        "status": "active",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "messages": [
            {"role": "user", "content": "你好", "timestamp": datetime.now(timezone.utc).isoformat()},
            {"role": "assistant", "content": "你好！有什么可以帮助你的？", "timestamp": datetime.now(timezone.utc).isoformat()},
        ],
        "metrics": {"total_tokens": 100},
        "config_snapshot": {},
    }

    await store.set("test-session-001", session_data)
    assert mock_cursor.execute.called

    insert_sql = mock_cursor.execute.call_args[0][0]
    assert "INSERT INTO sessions" in insert_sql
    assert "ON DUPLICATE KEY UPDATE" in insert_sql


# ========== 测试3: UPSERT 更新 ==========

@pytest.mark.asyncio
async def test_mysql_store_upsert():
    """测试重复写入同一 session_id 时执行更新而非报错。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()
    mock_cursor.execute = AsyncMock()
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    session_data_v1 = {
        "session_id": "test-session-002",
        "title": "版本1",
        "status": "active",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "messages": [],
        "metrics": {},
        "config_snapshot": {},
    }

    session_data_v2 = {
        **session_data_v1,
        "title": "版本2",
        "messages": [
            {"role": "user", "content": "新消息", "timestamp": datetime.now(timezone.utc).isoformat()},
        ],
    }

    await store.set("test-session-002", session_data_v1)
    await store.set("test-session-002", session_data_v2)

    assert mock_cursor.execute.call_count == 2
    for call in mock_cursor.execute.call_args_list:
        sql = call[0][0]
        assert "ON DUPLICATE KEY UPDATE" in sql


# ========== 测试4: 删除 ==========

@pytest.mark.asyncio
async def test_mysql_store_delete():
    """测试删除会话。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()
    mock_cursor.rowcount = 1
    mock_cursor.execute = AsyncMock()
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    deleted = await store.delete("test-session-001")
    assert deleted is True

    delete_sql = mock_cursor.execute.call_args[0][0]
    assert "DELETE FROM sessions" in delete_sql


@pytest.mark.asyncio
async def test_mysql_store_delete_not_found():
    """测试删除不存在的会话返回 False。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()
    mock_cursor.rowcount = 0
    mock_cursor.execute = AsyncMock()
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    deleted = await store.delete("non-existent-id")
    assert deleted is False


# ========== 测试5: 列表查询 ==========

@pytest.mark.asyncio
async def test_mysql_store_list_sessions():
    """测试列出会话列表，按更新时间倒序。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()

    now = datetime.now(timezone.utc).isoformat()
    mock_rows = [
        ("session-2", None, "会话2", "active", now, now),
        ("session-1", "user1", "会话1", "active", now, now),
    ]

    mock_cursor.execute = AsyncMock()
    mock_cursor.fetchall = AsyncMock(return_value=mock_rows)
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    sessions = await store.list_sessions()
    assert len(sessions) == 2
    assert sessions[0]["session_id"] == "session-2"
    assert sessions[1]["session_id"] == "session-1"

    list_sql = mock_cursor.execute.call_args[0][0]
    assert "ORDER BY updated_at DESC" in list_sql


@pytest.mark.asyncio
async def test_mysql_store_list_sessions_by_user():
    """测试按用户 ID 过滤会话列表。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()
    mock_cursor.execute = AsyncMock()
    mock_cursor.fetchall = AsyncMock(return_value=[])
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    await store.list_sessions(user_id="user1")

    list_sql = mock_cursor.execute.call_args[0][0]
    assert "WHERE user_id" in list_sql


# ========== 测试6: 工具调用信息完整保留 ==========

@pytest.mark.asyncio
async def test_mysql_store_messages_with_tool_calls():
    """测试工具调用信息完整保留，不截取。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()
    mock_cursor.execute = AsyncMock()
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    long_result = "A" * 5000

    session_data = {
        "session_id": "test-tool-calls",
        "title": "工具调用测试",
        "status": "active",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "messages": [
            {
                "role": "user",
                "content": "查询苹果股价",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            {
                "role": "assistant",
                "content": "苹果公司的最新股价为 $312.06",
                "tool_calls": [
                    {
                        "function": {
                            "name": "web_search",
                            "arguments": {"query": "AAPL stock price", "num_results": 1},
                        },
                        "result_summary": long_result,
                        "error": None,
                        "iteration": 1,
                    }
                ],
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        ],
        "metrics": {},
        "config_snapshot": {},
    }

    await store.set("test-tool-calls", session_data)

    call_args = mock_cursor.execute.call_args
    params = call_args[0][1]

    messages_json = params.get("messages")
    assert messages_json is not None
    parsed = json.loads(messages_json) if isinstance(messages_json, str) else messages_json
    assistant_msg = parsed[1]
    assert assistant_msg["role"] == "assistant"
    assert len(assistant_msg["tool_calls"]) == 1
    tc = assistant_msg["tool_calls"][0]
    assert tc["result_summary"] == long_result
    assert len(tc["result_summary"]) == 5000


# ========== 测试7: 连接失败提示 ==========

@pytest.mark.asyncio
async def test_mysql_store_connection_failed():
    """测试 MySQL 连接失败时抛出明确异常。"""
    store = _make_store()

    with patch("src.memory.session_stores.database_store.aiomysql") as mock_aiomysql:
        mock_aiomysql.create_pool = AsyncMock(side_effect=ConnectionRefusedError("Connection refused"))
        with pytest.raises(RuntimeError, match="MySQL 连接失败"):
            await store.initialize()


@pytest.mark.asyncio
async def test_mysql_store_missing_dependency():
    """测试 aiomysql 未安装时抛出 ImportError。"""
    store = _make_store()

    with patch.dict("sys.modules", {"aiomysql": None}):
        with patch("src.memory.session_stores.database_store.aiomysql", None):
            with pytest.raises(ImportError, match="aiomysql"):
                await store.initialize()


# ========== 测试8: get 方法 ==========

@pytest.mark.asyncio
async def test_mysql_store_get_existing():
    """测试获取已存在的会话。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()

    now = datetime.now(timezone.utc).isoformat()
    messages_json = json.dumps([
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "你好！"},
    ], ensure_ascii=False)

    mock_cursor.execute = AsyncMock()
    mock_cursor.fetchone = AsyncMock(return_value=(
        "test-session-001", "user1", "测试会话", "active", now, now,
        messages_json, "{}", "{}",
    ))
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    data = await store.get("test-session-001")
    assert data is not None
    assert data["session_id"] == "test-session-001"
    assert len(data["messages"]) == 2


@pytest.mark.asyncio
async def test_mysql_store_get_not_found():
    """测试获取不存在的会话返回 None。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()
    mock_cursor.execute = AsyncMock()
    mock_cursor.fetchone = AsyncMock(return_value=None)
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    data = await store.get("non-existent-id")
    assert data is None


# ========== 测试9: exists 方法 ==========

@pytest.mark.asyncio
async def test_mysql_store_exists():
    """测试检查会话是否存在。"""
    store = _make_store()
    mock_cursor = _make_mock_cursor()
    mock_cursor.execute = AsyncMock()
    mock_cursor.fetchone = AsyncMock(return_value=(1,))
    mock_conn = _make_mock_conn(mock_cursor)
    _setup_pool_acquire(store, mock_conn)

    exists = await store.exists("test-session-001")
    assert exists is True


# ========== 测试10: 延迟初始化 ==========

@pytest.mark.asyncio
async def test_mysql_store_lazy_init():
    """测试延迟初始化：首次调用方法时自动创建连接池。"""
    store = _make_store()

    mock_pool = AsyncMock()
    mock_pool._closed = False

    mock_cursor = _make_mock_cursor()
    mock_cursor.execute = AsyncMock()
    mock_cursor.fetchone = AsyncMock(return_value=None)
    mock_conn = _make_mock_conn(mock_cursor)

    mock_pool_ctx = MagicMock()
    mock_pool_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_pool_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire = MagicMock(return_value=mock_pool_ctx)

    with patch("src.memory.session_stores.database_store.aiomysql") as mock_aiomysql:
        mock_aiomysql.create_pool = AsyncMock(return_value=mock_pool)

        assert store._pool is None

        await store.exists("test-id")

        mock_aiomysql.create_pool.assert_called_once()
        assert store._pool is not None
