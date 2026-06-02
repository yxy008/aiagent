"""ChromaDB 向量存储实现 — 轻量级进程内向量数据库。

ChromaDB 是一款轻量级向量数据库，支持持久化和临时两种模式，
适合中小规模语义搜索场景。
"""

from typing import Any

import structlog

from src.memory.vector_stores.base import VectorStore

logger = structlog.get_logger(__name__)  # 结构化日志记录器


class ChromaVectorStore(VectorStore):
    """基于 ChromaDB 的向量存储后端 — 轻量级，可运行在进程内。

    支持两种模式：
    - PersistentClient: 数据持久化到磁盘，重启不丢失
    - EphemeralClient: 数据仅存于内存，进程结束后丢失
    """

    def __init__(self, persist_directory: str | None = None):
        """初始化 ChromaDB 向量存储。

        参数:
            persist_directory: 持久化目录路径。
                              如果为 None，使用 EphemeralClient（内存模式）；
                              如果指定路径，使用 PersistentClient（磁盘模式）。
        """
        self.persist_directory = persist_directory
        self._client = None  # ChromaDB 客户端实例，initialize() 后赋值

    async def initialize(self) -> None:
        """初始化 ChromaDB 客户端连接。

        根据 persist_directory 决定使用持久化还是临时模式。
        如果 chromadb 库未安装，记录警告并将客户端设为 None。
        """
        try:
            import chromadb  # 延迟导入，避免依赖未安装时崩溃
            if self.persist_directory:
                # 持久化模式：数据存储在指定目录
                self._client = chromadb.PersistentClient(path=self.persist_directory)
            else:
                # 临时模式：数据仅存在于内存中
                self._client = chromadb.EphemeralClient()
            logger.info("chroma.connected", persist=self.persist_directory)
        except ImportError:
            logger.warning("chroma.not_installed", message="pip install chromadb")
            self._client = None  # 客户端不可用，后续操作静默跳过

    async def upsert(
        self,
        collection: str,
        ids: list[str],
        vectors: list[list[float]],
        metadata: list[dict[str, Any]],
    ) -> None:
        """向 ChromaDB 集合插入或更新向量。

        使用 get_or_create_collection 自动创建不存在的集合。
        ChromaDB 的 upsert 方法会自动处理插入/更新。

        参数:
            collection: 集合名称
            ids: 向量 ID 列表
            vectors: 嵌入向量列表
            metadata: 元数据列表
        """
        if not self._client:
            return  # 客户端不可用时静默跳过
        try:
            # 获取或创建集合（自动处理集合不存在的情况）
            coll = self._client.get_or_create_collection(collection)
            coll.upsert(ids=ids, embeddings=vectors, metadatas=metadata)
        except Exception as e:
            logger.error("chroma.upsert_error", error=str(e))

    async def search(
        self,
        collection: str,
        query_vector: list[float],
        top_k: int = 5,
        filter_expr: str | None = None,
    ) -> list[dict[str, Any]]:
        """在 ChromaDB 集合中搜索最相似的向量。

        参数:
            collection: 集合名称
            query_vector: 查询向量
            top_k: 返回结果数量
            filter_expr: 可选的过滤表达式（ChromaDB 支持元数据过滤）

        返回:
            搜索结果列表，每项包含 id、score 和 metadata。
        """
        if not self._client:
            return []
        try:
            # 获取或创建集合
            coll = self._client.get_or_create_collection(collection)
            # 执行向量查询
            results = coll.query(query_embeddings=[query_vector], n_results=top_k)
            # 检查结果是否有效
            if not results or not results.get("ids") or not results["ids"][0]:
                return []
            # 格式化结果为统一结构
            return [
                {
                    "id": results["ids"][0][i],
                    "score": results.get("distances", [[0]])[0][i],  # 距离值（越小越相似）
                    "metadata": results.get("metadatas", [[{}]])[0][i] or {},
                }
                for i in range(len(results["ids"][0]))
            ]
        except Exception:
            return []  # 搜索异常时返回空列表

    async def delete(self, collection: str, ids: list[str]) -> None:
        """从 ChromaDB 集合中删除指定向量。

        参数:
            collection: 集合名称
            ids: 要删除的向量 ID 列表
        """
        if not self._client:
            return
        try:
            # 获取已存在的集合（不创建新集合）
            coll = self._client.get_collection(collection)
            coll.delete(ids=ids)
        except Exception:
            pass  # 删除失败时静默忽略

    async def close(self) -> None:
        """关闭 ChromaDB 客户端，释放资源。"""
        self._client = None  # 重置客户端引用