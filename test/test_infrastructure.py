"""TDD 测试 - 可插拔基础设施。

覆盖 spec S005（可插拔基础设施）中的核心契约：
- 会话存储：InMemorySessionStore 的 CRUD + TTL 过期
- 向量存储：InMemoryVectorStore 的 upsert/search/delete + 余弦相似度
- ABC 抽象接口：所有后端必须实现统一方法
- 配置驱动切换：切换后端只需修改配置值

关联文档: doc/api_interaction.md
"""

import asyncio
import time

import pytest

from src.memory.session_stores.base import SessionStoreBackend
from src.memory.session_stores.memory_store import InMemorySessionStore
from src.memory.vector_stores.base import VectorStore
from src.memory.vector_stores.memory_store import InMemoryVectorStore


# ============================================================
# InMemorySessionStore 测试
# ============================================================

class TestInMemorySessionStore:
    """InMemorySessionStore 会话存储测试。

    契约（S005）：
    - CRUD 操作：set/get/delete/exists/list_sessions
    - TTL 过期机制
    - 线程安全
    """

    @pytest.mark.asyncio
    async def test_initialize(self):
        """正向：初始化不抛出异常。"""
        store = InMemorySessionStore()
        await store.initialize()

    @pytest.mark.asyncio
    async def test_set_and_get(self):
        """正向：存储并获取会话数据。"""
        store = InMemorySessionStore()
        await store.initialize()

        data = {"session_id": "test-123", "messages": [], "status": "active"}
        await store.set("test-123", data)

        result = await store.get("test-123")
        assert result is not None
        assert result["session_id"] == "test-123"  # type: ignore[index]
        assert result["status"] == "active"  # type: ignore[index]

    @pytest.mark.asyncio
    async def test_get_nonexistent(self):
        """正向：获取不存在的会话返回 None。"""
        store = InMemorySessionStore()
        await store.initialize()

        result = await store.get("nonexistent")
        assert result is None

    @pytest.mark.asyncio
    async def test_delete(self):
        """正向：删除会话。"""
        store = InMemorySessionStore()
        await store.initialize()

        await store.set("test-123", {"data": "value"})
        deleted = await store.delete("test-123")
        assert deleted is True

        result = await store.get("test-123")
        assert result is None

    @pytest.mark.asyncio
    async def test_delete_nonexistent(self):
        """正向：删除不存在的会话返回 False。"""
        store = InMemorySessionStore()
        await store.initialize()

        deleted = await store.delete("nonexistent")
        assert deleted is False

    @pytest.mark.asyncio
    async def test_exists(self):
        """正向：检查会话是否存在。"""
        store = InMemorySessionStore()
        await store.initialize()

        await store.set("test-123", {"data": "value"})
        assert await store.exists("test-123") is True
        assert await store.exists("nonexistent") is False

    @pytest.mark.asyncio
    async def test_list_sessions(self):
        """正向：列出所有会话。"""
        store = InMemorySessionStore()
        await store.initialize()

        await store.set("s1", {"session_id": "s1"})
        await store.set("s2", {"session_id": "s2"})

        sessions = await store.list_sessions()
        assert len(sessions) == 2

    @pytest.mark.asyncio
    async def test_list_sessions_with_user_filter(self):
        """正向：按用户 ID 过滤会话。"""
        store = InMemorySessionStore()
        await store.initialize()

        await store.set("s1", {"session_id": "s1", "user_id": "user_a"})
        await store.set("s2", {"session_id": "s2", "user_id": "user_b"})

        sessions = await store.list_sessions(user_id="user_a")
        assert len(sessions) == 1
        assert sessions[0]["user_id"] == "user_a"

    @pytest.mark.asyncio
    async def test_list_sessions_limit(self):
        """正向：限制返回数量。"""
        store = InMemorySessionStore()
        await store.initialize()

        for i in range(10):
            await store.set(f"s{i}", {"session_id": f"s{i}"})

        sessions = await store.list_sessions(limit=3)
        assert len(sessions) == 3

    @pytest.mark.asyncio
    async def test_ttl_expiry(self):
        """正向：TTL 过期后会话自动清理。"""
        store = InMemorySessionStore()
        await store.initialize()

        await store.set("test-123", {"data": "value"}, ttl_seconds=1)

        # 立即获取应存在
        result = await store.get("test-123")
        assert result is not None

        # 等待过期
        await asyncio.sleep(1.5)

        result = await store.get("test-123")
        assert result is None

    @pytest.mark.asyncio
    async def test_ttl_not_expired(self):
        """正向：TTL 未过期时会话仍存在。"""
        store = InMemorySessionStore()
        await store.initialize()

        await store.set("test-123", {"data": "value"}, ttl_seconds=60)

        result = await store.get("test-123")
        assert result is not None

    @pytest.mark.asyncio
    async def test_data_isolation(self):
        """正向：返回的数据是深拷贝，修改不影响内部。"""
        store = InMemorySessionStore()
        await store.initialize()

        await store.set("test-123", {"data": "original"})
        result = await store.get("test-123")
        assert result is not None
        result["data"] = "modified"  # type: ignore[index]

        # 再次获取应仍是原始值
        result2 = await store.get("test-123")
        assert result2 is not None
        assert result2["data"] == "original"  # type: ignore[index]

    @pytest.mark.asyncio
    async def test_overwrite_existing(self):
        """正向：覆盖已存在的会话。"""
        store = InMemorySessionStore()
        await store.initialize()

        await store.set("test-123", {"version": 1})
        await store.set("test-123", {"version": 2})

        result = await store.get("test-123")
        assert result is not None
        assert result["version"] == 2  # type: ignore[index]

    @pytest.mark.asyncio
    async def test_close_clears_data(self):
        """正向：close 清空所有数据。"""
        store = InMemorySessionStore()
        await store.initialize()

        await store.set("test-123", {"data": "value"})
        await store.close()

        result = await store.get("test-123")
        assert result is None


# ============================================================
# InMemoryVectorStore 测试
# ============================================================

class TestInMemoryVectorStore:
    """InMemoryVectorStore 向量存储测试。

    契约（S005）：
    - upsert: 插入/更新向量
    - search: 余弦相似度搜索
    - delete: 删除向量
    """

    @pytest.mark.asyncio
    async def test_initialize(self):
        """正向：初始化不抛出异常。"""
        store = InMemoryVectorStore()
        await store.initialize()

    @pytest.mark.asyncio
    async def test_upsert_and_search(self):
        """正向：插入向量后搜索。"""
        store = InMemoryVectorStore()
        await store.initialize()

        # 插入两个向量
        await store.upsert(
            collection="test",
            ids=["v1", "v2"],
            vectors=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            metadata=[{"label": "A"}, {"label": "B"}],
        )

        # 搜索与 [1,0,0] 最相似的向量
        results = await store.search("test", [1.0, 0.0, 0.0], top_k=2)
        assert len(results) == 2
        # 第一个结果应与查询向量最相似
        assert results[0]["id"] == "v1"
        assert results[0]["score"] > 0.9  # 余弦相似度接近 1

    @pytest.mark.asyncio
    async def test_search_empty_collection(self):
        """边界：搜索空集合返回空列表。"""
        store = InMemoryVectorStore()
        await store.initialize()

        results = await store.search("nonexistent", [1.0, 0.0], top_k=5)
        assert results == []

    @pytest.mark.asyncio
    async def test_search_top_k(self):
        """正向：top_k 限制返回数量。"""
        store = InMemoryVectorStore()
        await store.initialize()

        vectors = [[float(i), 0.0, 0.0] for i in range(10)]
        ids = [f"v{i}" for i in range(10)]
        metadata = [{"index": i} for i in range(10)]

        await store.upsert("test", ids, vectors, metadata)

        results = await store.search("test", [1.0, 0.0, 0.0], top_k=3)
        assert len(results) == 3

    @pytest.mark.asyncio
    async def test_search_sorted_by_score(self):
        """正向：搜索结果按相似度降序排列。"""
        store = InMemoryVectorStore()
        await store.initialize()

        await store.upsert(
            collection="test",
            ids=["v1", "v2", "v3"],
            vectors=[[1.0, 0.0], [0.5, 0.5], [0.0, 1.0]],
            metadata=[{}, {}, {}],
        )

        results = await store.search("test", [1.0, 0.0], top_k=3)
        scores = [r["score"] for r in results]
        assert scores == sorted(scores, reverse=True)

    @pytest.mark.asyncio
    async def test_delete_vectors(self):
        """正向：删除向量后搜索不到。"""
        store = InMemoryVectorStore()
        await store.initialize()

        await store.upsert(
            collection="test",
            ids=["v1", "v2"],
            vectors=[[1.0, 0.0], [0.0, 1.0]],
            metadata=[{}, {}],
        )

        await store.delete("test", ["v1"])

        results = await store.search("test", [1.0, 0.0], top_k=5)
        ids = [r["id"] for r in results]
        assert "v1" not in ids
        assert "v2" in ids

    @pytest.mark.asyncio
    async def test_delete_nonexistent_collection(self):
        """边界：删除不存在的集合不抛出异常。"""
        store = InMemoryVectorStore()
        await store.initialize()

        await store.delete("nonexistent", ["v1"])  # 不应抛出异常

    @pytest.mark.asyncio
    async def test_cosine_similarity_zero_vector(self):
        """边界：零向量查询返回相似度 0。"""
        store = InMemoryVectorStore()
        await store.initialize()

        await store.upsert(
            collection="test",
            ids=["v1"],
            vectors=[[1.0, 0.0]],
            metadata=[{}],
        )

        results = await store.search("test", [0.0, 0.0], top_k=1)
        assert len(results) == 1
        assert results[0]["score"] == 0.0

    @pytest.mark.asyncio
    async def test_close_clears_data(self):
        """正向：close 清空所有数据。"""
        store = InMemoryVectorStore()
        await store.initialize()

        await store.upsert("test", ["v1"], [[1.0, 0.0]], [{}])
        await store.close()

        results = await store.search("test", [1.0, 0.0], top_k=1)
        assert results == []

    @pytest.mark.asyncio
    async def test_multiple_collections(self):
        """正向：支持多个集合。"""
        store = InMemoryVectorStore()
        await store.initialize()

        await store.upsert("col_a", ["v1"], [[1.0, 0.0]], [{"label": "A"}])
        await store.upsert("col_b", ["v2"], [[0.0, 1.0]], [{"label": "B"}])

        results_a = await store.search("col_a", [1.0, 0.0], top_k=1)
        results_b = await store.search("col_b", [0.0, 1.0], top_k=1)

        assert len(results_a) == 1
        assert len(results_b) == 1
        assert results_a[0]["id"] == "v1"
        assert results_b[0]["id"] == "v2"


# ============================================================
# ABC 抽象接口测试
# ============================================================

class TestAbstractInterfaces:
    """ABC 抽象接口测试。

    契约（S005）：
    - SessionStoreBackend 定义统一接口
    - VectorStore 定义统一接口
    - 不能直接实例化抽象类
    """

    def test_session_store_backend_is_abstract(self):
        """正向：SessionStoreBackend 是抽象类，不能直接实例化。"""
        with pytest.raises(TypeError):
            SessionStoreBackend()  # type: ignore[abstract]

    def test_vector_store_is_abstract(self):
        """正向：VectorStore 是抽象类，不能直接实例化。"""
        with pytest.raises(TypeError):
            VectorStore()  # type: ignore[abstract]

    def test_in_memory_session_store_is_subclass(self):
        """正向：InMemorySessionStore 是 SessionStoreBackend 的子类。"""
        assert issubclass(InMemorySessionStore, SessionStoreBackend)

    def test_in_memory_vector_store_is_subclass(self):
        """正向：InMemoryVectorStore 是 VectorStore 的子类。"""
        assert issubclass(InMemoryVectorStore, VectorStore)

    def test_session_store_required_methods(self):
        """正向：SessionStoreBackend 定义了所有必需方法。"""
        required = ["initialize", "get", "set", "delete", "exists", "list_sessions", "close"]
        for method in required:
            assert hasattr(SessionStoreBackend, method)

    def test_vector_store_required_methods(self):
        """正向：VectorStore 定义了所有必需方法。"""
        required = ["initialize", "upsert", "search", "delete", "close"]
        for method in required:
            assert hasattr(VectorStore, method)
