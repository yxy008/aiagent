"""向量存储抽象基类 — 长期记忆的可插拔后端（Milvus、ChromaDB、内存）。

定义了所有向量存储后端必须实现的统一接口，使 LongTermMemory 可以
透明切换不同的向量数据库实现，支持语义搜索功能。
"""

from abc import ABC, abstractmethod
from typing import Any


class VectorStore(ABC):
    """语义搜索向量数据库抽象基类。

    所有向量存储实现（MilvusVectorStore、ChromaVectorStore、InMemoryVectorStore）
    必须继承此类并实现所有抽象方法。采用异步接口设计以支持远程数据库。
    """

    @abstractmethod
    async def initialize(self) -> None:
        """连接到数据库并在需要时创建集合。

        用于建立连接、检查/创建集合等一次性初始化操作。
        应在存储操作之前调用。
        """
        ...

    @abstractmethod
    async def upsert(
        self,
        collection: str,
        ids: list[str],
        vectors: list[list[float]],
        metadata: list[dict[str, Any]],
    ) -> None:
        """插入或更新向量及其关联的元数据。

        如果 ID 已存在则更新，不存在则插入（upsert 语义）。

        参数:
            collection: 目标集合名称
            ids: 向量唯一标识符列表
            vectors: 向量列表，每个向量为浮点数列表
            metadata: 元数据列表，与 ids 一一对应
        """
        ...

    @abstractmethod
    async def search(
        self,
        collection: str,
        query_vector: list[float],
        top_k: int = 5,
        filter_expr: str | None = None,
    ) -> list[dict[str, Any]]:
        """搜索与查询向量最相似的 top_k 个向量。

        返回结果按相似度降序排列。

        参数:
            collection: 目标集合名称
            query_vector: 查询向量
            top_k: 返回最相似结果的数量，默认 5
            filter_expr: 可选的标量过滤表达式

        返回:
            结果列表，每项包含 id、score（相似度分数）和 metadata（元数据）。
        """
        ...

    @abstractmethod
    async def delete(self, collection: str, ids: list[str]) -> None:
        """根据 ID 列表删除向量。

        参数:
            collection: 目标集合名称
            ids: 要删除的向量 ID 列表
        """
        ...

    @abstractmethod
    async def close(self) -> None:
        """释放数据库连接和资源。

        应在应用关闭时调用，确保连接正确释放。
        """
        ...