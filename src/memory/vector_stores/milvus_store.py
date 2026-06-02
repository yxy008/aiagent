"""Milvus 向量存储实现 — 生产级语义搜索后端。

Milvus 是一款高性能、分布式的向量数据库，专为大规模向量搜索场景设计。
需要 Docker 运行 Milvus 服务（默认端口 localhost:19530）。
"""

from typing import Any

import structlog

from src.memory.vector_stores.base import VectorStore

logger = structlog.get_logger(__name__)  # 结构化日志记录器


class MilvusVectorStore(VectorStore):
    """基于 Milvus 的向量存储后端，用于生产级语义搜索。

    依赖：pip install pymilvus
    需要：Docker 运行 Milvus 服务（通常位于 localhost:19530）

    支持基于 IVF_FLAT 索引的向量搜索，采用 COSINE 相似度度量。
    """

    def __init__(
        self,
        host: str = "localhost",  # Milvus 服务器主机地址
        port: int = 19530,  # Milvus 服务端口
        user: str = "",  # 认证用户名（可选）
        password: str = "",  # 认证密码（可选）
        db_name: str = "default",  # 数据库名称
        default_dimension: int = 1536,  # 默认向量维度（与 embedding 模型匹配）
    ):
        """初始化 Milvus 向量存储。

        参数:
            host: Milvus 服务主机地址
            port: Milvus 服务端口，默认 19530
            user: 认证用户名，空字符串表示无认证
            password: 认证密码
            db_name: Milvus 数据库名称，默认 "default"
            default_dimension: 向量默认维度，用于自动创建集合时的 schema 定义
        """
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.db_name = db_name
        self.default_dimension = default_dimension
        self._client = None  # PyMilvus 客户端实例
        self._collections: dict[str, Any] = {}  # 集合状态缓存，避免重复创建

    async def initialize(self) -> None:
        """初始化 Milvus 客户端连接。

        如果 pymilvus 未安装或连接失败，记录警告并将客户端设为 None，
        后续操作会静默跳过。
        """
        try:
            from pymilvus import MilvusClient, DataType  # 延迟导入
            self._client = MilvusClient(
                uri=f"http://{self.host}:{self.port}",  # Milvus HTTP API 地址
                token=f"{self.user}:{self.password}" if self.user else "",  # 认证令牌
                db_name=self.db_name,
            )
            logger.info("milvus.connected", host=self.host, port=self.port)
        except ImportError:
            logger.warning("milvus.not_installed", message="pip install pymilvus")
            self._client = None
        except Exception as e:
            logger.warning("milvus.connection_failed", error=str(e))
            self._client = None

    async def _ensure_collection(self, collection: str, dimension: int) -> Any:
        """确保指定集合存在，如果不存在则自动创建。

        集合自动创建时：
        1. 定义 schema：id（主键 VARCHAR）和 vector（FLOAT_VECTOR）
        2. 创建 IVF_FLAT 索引，使用 COSINE 距离度量
        3. 加载集合到内存以支持搜索

        参数:
            collection: 集合名称
            dimension: 向量维度

        返回:
            True 表示集合可用，None/False 表示不可用。
        """
        # 检查缓存：如果已确认集合存在，直接返回
        if collection in self._collections:
            return self._collections[collection]

        if not self._client:
            return None

        try:
            from pymilvus import DataType  # 延迟导入 DataType

            # 集合已存在则记录缓存并返回
            if self._client.has_collection(collection):
                self._collections[collection] = True
                return True

            # 创建集合 schema（自动 ID 关闭，启用动态字段）
            schema = self._client.create_schema(
                auto_id=False,  # 手动指定 ID
                enable_dynamic_field=True,  # 允许存储任意额外字段
            )
            # 添加主键字段：id（字符串类型，最大 64 字符）
            schema.add_field("id", DataType.VARCHAR, is_primary=True, max_length=64)
            # 添加向量字段：vector（浮点向量，维度由参数指定）
            schema.add_field("vector", DataType.FLOAT_VECTOR, dim=dimension)

            # 创建集合
            self._client.create_collection(
                collection_name=collection,
                schema=schema,
            )

            # 创建 IVF_FLAT 索引
            index_params = self._client.prepare_index_params()
            index_params.add_index(
                field_name="vector",
                index_type="IVF_FLAT",  # 倒排文件索引，平衡精度和性能
                metric_type="COSINE",  # 余弦相似度度量
                params={"nlist": 128},  # 聚类中心数量
            )
            self._client.create_index(collection, index_params)
            # 将集合加载到内存以便搜索使用
            self._client.load_collection(collection)

            self._collections[collection] = True
            logger.info("milvus.collection_created", collection=collection, dimension=dimension)
            return True
        except Exception as e:
            logger.error("milvus.create_collection_error", collection=collection, error=str(e))
            self._collections[collection] = False
            return False

    async def upsert(
        self,
        collection: str,
        ids: list[str],
        vectors: list[list[float]],
        metadata: list[dict[str, Any]],
    ) -> None:
        """向 Milvus 集合插入或更新向量数据。

        参数:
            collection: 集合名称
            ids: 向量 ID 列表
            vectors: 向量列表
            metadata: 元数据列表
        """
        # 使用第一个向量的维度，或使用默认维度
        dimension = len(vectors[0]) if vectors else self.default_dimension
        ok = await self._ensure_collection(collection, dimension)
        if not ok or not self._client:
            return  # 集合不可用则跳过

        # 构建插入数据：将 id、vector 和 metadata 合并为每行的 dict
        data = []
        for i, vec in zip(ids, vectors):
            row: dict[str, Any] = {"id": i, "vector": vec}
            if metadata:
                # 获取当前 ID 对应的元数据
                meta = metadata[ids.index(i)] if i in ids else {}
                row.update(meta)  # 将元数据字段合并到行中
            data.append(row)

        try:
            self._client.upsert(collection_name=collection, data=data)
        except Exception as e:
            logger.error("milvus.upsert_error", collection=collection, error=str(e))

    async def search(
        self,
        collection: str,
        query_vector: list[float],
        top_k: int = 5,
        filter_expr: str | None = None,
    ) -> list[dict[str, Any]]:
        """在 Milvus 集合中搜索最相似的向量。

        参数:
            collection: 集合名称
            query_vector: 查询向量
            top_k: 返回结果数量
            filter_expr: 标量过滤表达式（如 'user_id == "user123"'）

        返回:
            搜索结果列表，每项包含 id、score 和 metadata。
        """
        if not self._client:
            return []

        dimension = len(query_vector)  # 从查询向量获取维度
        ok = await self._ensure_collection(collection, dimension)
        if not ok:
            return []

        try:
            results = self._client.search(
                collection_name=collection,
                data=[query_vector],
                limit=top_k,
                filter=filter_expr,  # 标量过滤条件
                output_fields=["*"],  # 返回所有字段
            )
            # 检查是否有有效结果
            if not results or not results[0]:
                return []

            # 格式化结果：区分 id/vector/distance 字段和元数据字段
            return [
                {
                    "id": hit.get("id", ""),  # 实体 ID
                    "score": hit.get("distance", 0.0),  # COSINE 距离（实际上是相似度）
                    # 除 id、vector、distance 外的字段都归入 metadata
                    "metadata": {k: v for k, v in hit.items() if k not in ("id", "vector", "distance")},
                }
                for hit in results[0]
            ]
        except Exception as e:
            logger.error("milvus.search_error", collection=collection, error=str(e))
            return []

    async def delete(self, collection: str, ids: list[str]) -> None:
        """从 Milvus 集合中删除指定 ID 的向量。

        参数:
            collection: 集合名称
            ids: 要删除的向量 ID 列表
        """
        if not self._client:
            return
        try:
            self._client.delete(collection_name=collection, ids=ids)
        except Exception:
            pass  # 删除失败时静默忽略

    async def close(self) -> None:
        """关闭 Milvus 客户端连接，释放网络资源。

        应在应用关闭时调用，确保连接正确释放。
        """
        if self._client:
            self._client.close()
            self._client = None  # 重置客户端引用
            logger.info("milvus.closed")