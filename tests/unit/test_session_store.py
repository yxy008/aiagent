"""内存会话存储测试 — InMemorySessionStore 和 SessionStoreBackend 的单元测试。

测试覆盖：
- InMemorySessionStore 的基本 CRUD 操作
- TTL 过期机制
- 深拷贝行为（隔离内外部数据）
- 按用户 ID 过滤和分页
- SessionStoreBackend 抽象基类验证
"""

import asyncio

import pytest

from src.memory.session_stores.base import SessionStoreBackend
from src.memory.session_stores.memory_store import InMemorySessionStore


class TestInMemorySessionStore:
    """测试 InMemorySessionStore 的所有操作。"""

    @pytest.fixture
    def store(self):
        """创建 InMemorySessionStore 实例。"""
        return InMemorySessionStore()

    @pytest.mark.asyncio
    async def test_initialize_succeeds(self, store):
        """初始化应成功完成（内存存储无需特殊初始化）。"""
        await store.initialize()

    @pytest.mark.asyncio
    async def test_set_and_get(self, store):
        """set 后 get 能获取到数据。"""
        await store.set("session-1", {"user_id": "user-a", "data": "hello"})
        result = await store.get("session-1")
        assert result is not None
        assert result["user_id"] == "user-a"
        assert result["data"] == "hello"

    @pytest.mark.asyncio
    async def test_get_nonexistent_returns_none(self, store):
        """get 不存在的会话应返回 None。"""
        result = await store.get("nonexistent-session")
        assert result is None

    @pytest.mark.asyncio
    async def test_delete_existing_returns_true(self, store):
        """delete 存在的会话应返回 True。"""
        await store.set("session-2", {"value": 42})
        deleted = await store.delete("session-2")
        assert deleted is True

    @pytest.mark.asyncio
    async def test_delete_nonexistent_returns_false(self, store):
        """delete 不存在的会话应返回 False。"""
        deleted = await store.delete("nonexistent-session")
        assert deleted is False

    @pytest.mark.asyncio
    async def test_exists_returns_true(self, store):
        """exists 对存在的会话应返回 True。"""
        await store.set("session-3", {"data": "test"})
        exists = await store.exists("session-3")
        assert exists is True

    @pytest.mark.asyncio
    async def test_exists_returns_false_for_nonexistent(self, store):
        """exists 对不存在的会话应返回 False。"""
        exists = await store.exists("nonexistent")
        assert exists is False

    @pytest.mark.asyncio
    async def test_list_sessions_returns_list(self, store):
        """list_sessions 应返回会话数据列表。"""
        await store.set("s1", {"user_id": "u1", "msg": "a"})
        await store.set("s2", {"user_id": "u1", "msg": "b"})
        sessions = await store.list_sessions()
        assert isinstance(sessions, list)
        assert len(sessions) == 2

    @pytest.mark.asyncio
    async def test_list_sessions_filter_by_user_id(self, store):
        """list_sessions 应按 user_id 过滤。"""
        await store.set("s1", {"user_id": "alice", "msg": "hello"})
        await store.set("s2", {"user_id": "bob", "msg": "world"})
        await store.set("s3", {"user_id": "alice", "msg": "again"})
        result = await store.list_sessions(user_id="alice")
        assert len(result) == 2
        for session in result:
            assert session["user_id"] == "alice"

    @pytest.mark.asyncio
    async def test_list_sessions_limit(self, store):
        """list_sessions 应按 limit 限制返回数量。"""
        for i in range(10):
            await store.set(f"s{i}", {"user_id": "u", "index": i})
        result = await store.list_sessions(limit=3)
        assert len(result) == 3

    @pytest.mark.asyncio
    async def test_set_delete_get_returns_none(self, store):
        """set 后 delete 再 get 应返回 None。"""
        await store.set("session-4", {"data": "value"})
        await store.delete("session-4")
        result = await store.get("session-4")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_returns_deep_copy(self, store):
        """get 返回的是深拷贝，修改返回值不应影响存储。"""
        await store.set("session-5", {"nested": {"key": "original"}})
        result = await store.get("session-5")
        result["nested"]["key"] = "modified"
        result["new_field"] = "added"
        after_mod = await store.get("session-5")
        assert after_mod["nested"]["key"] == "original"
        assert "new_field" not in after_mod

    @pytest.mark.asyncio
    async def test_set_stores_deep_copy(self, store):
        """set 时深拷贝存储，修改原始 dict 不应影响存储。"""
        data = {"mutable": [1, 2, 3], "nested": {"key": "value"}}
        await store.set("session-6", data)
        data["mutable"].append(4)
        data["nested"]["key"] = "changed"
        data["new_field"] = "should not appear"
        result = await store.get("session-6")
        assert result["mutable"] == [1, 2, 3]
        assert result["nested"]["key"] == "value"
        assert "new_field" not in result

    @pytest.mark.asyncio
    async def test_set_without_ttl_does_not_expire(self, store):
        """set 不传 ttl 时应能正常获取到（不过期）。"""
        await store.set("session-no-ttl", {"data": "persistent"})
        result = await store.get("session-no-ttl")
        assert result is not None
        assert result["data"] == "persistent"

    @pytest.mark.asyncio
    async def test_set_with_ttl_expires(self, store):
        """set 传 ttl 后过期，get 应返回 None。"""
        await store.set("session-ttl", {"data": "temporary"}, ttl_seconds=1)
        result_before = await store.get("session-ttl")
        assert result_before is not None
        await asyncio.sleep(1.1)
        result_after = await store.get("session-ttl")
        assert result_after is None

    @pytest.mark.asyncio
    async def test_set_with_ttl_exists_returns_false_after_expiry(self, store):
        """set 传 ttl 过期后 exists 应返回 False。"""
        await store.set("session-ttl-exists", {"data": "temporary"}, ttl_seconds=1)
        exists_before = await store.exists("session-ttl-exists")
        assert exists_before is True
        await asyncio.sleep(1.1)
        exists_after = await store.exists("session-ttl-exists")
        assert exists_after is False

    @pytest.mark.asyncio
    async def test_close_clears_all_data(self, store):
        """close 应清空所有数据。"""
        await store.set("s1", {"data": "a"})
        await store.set("s2", {"data": "b"})
        assert await store.get("s1") is not None
        await store.close()
        assert await store.get("s1") is None
        assert await store.get("s2") is None
        assert await store.exists("s1") is False
        assert (await store.list_sessions()) == []

    @pytest.mark.asyncio
    async def test_list_sessions_cleans_expired(self, store):
        """list_sessions 应清理过期的会话。"""
        await store.set("s1", {"data": "a"})
        await store.set("s2", {"data": "b"}, ttl_seconds=1)
        await asyncio.sleep(1.1)
        sessions = await store.list_sessions()
        assert len(sessions) == 1
        assert sessions[0]["data"] == "a"

    @pytest.mark.asyncio
    async def test_set_overwrites_existing(self, store):
        """set 已存在的会话应覆盖旧数据。"""
        await store.set("session-7", {"data": "old"})
        await store.set("session-7", {"data": "new"})
        result = await store.get("session-7")
        assert result["data"] == "new"

    @pytest.mark.asyncio
    async def test_data_with_non_json_serializable(self, store):
        """set 存储非 JSON 可序列化的数据时，深拷贝会丢失不可序列化的部分。"""
        data = {
            "text": "hello",
            "fn": lambda x: x,  # 函数不可 JSON 序列化
        }
        await store.set("session-8", data)
        result = await store.get("session-8")
        assert result is not None
        assert result["text"] == "hello"
        assert "fn" not in result


class TestSessionStoreBackend:
    """测试 SessionStoreBackend 抽象基类。"""

    def test_cannot_instantiate_abstract_base(self):
        """SessionStoreBackend 是抽象基类，不能直接实例化。"""
        with pytest.raises(TypeError):
            SessionStoreBackend()

    def test_in_memory_is_subclass(self):
        """InMemorySessionStore 是 SessionStoreBackend 的子类。"""
        assert issubclass(InMemorySessionStore, SessionStoreBackend)

    def test_in_memory_instance_is_backend_instance(self):
        """InMemorySessionStore 实例也是 SessionStoreBackend 的实例。"""
        store = InMemorySessionStore()
        assert isinstance(store, SessionStoreBackend)