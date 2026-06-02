"""内存向量存储 — 用于开发/测试场景，无需外部数据库。

纯内存实现的向量存储，使用余弦相似度进行暴力搜索。
注意：不适合生产环境，搜索复杂度为 O(n)，数据在进程重启后丢失。
"""

import asyncio
import math
from typing import Any

from src.memory.vector_stores.base import VectorStore


class InMemoryVectorStore(VectorStore):
    """基于余弦相似度的内存向量存储。

    使用简单的暴力搜索（O(n)），不适合大规模向量搜索。
    适用于开发、测试和小规模数据场景。
    """

    def __init__(self):
        """初始化内存存储结构。

        数据结构：
        _data: 双层字典，collection_name -> 条目列表，
               每个条目包含 id、vector 和 metadata。
        """
        self._data: dict[str, dict[str, list[dict[str, Any]]]] = {}  # 集合数据存储

    async def initialize(self) -> None:
        """初始化操作（内存存储无需特殊初始化，空实现）。"""
        pass

    async def upsert(
        self,
        collection: str,
        ids: list[str],
        vectors: list[list[float]],
        metadata: list[dict[str, Any]],
    ) -> None:
        """插入或追加向量条目。

        注意：当前实现为追加模式，相同 ID 不会覆盖旧条目。

        参数:
            collection: 集合名称
            ids: 向量 ID 列表
            vectors: 向量列表
            metadata: 元数据列表
        """
        # 集合不存在时自动创建空列表
        if collection not in self._data:
            self._data[collection] = []
        # 使用 zip 同时迭代 id、向量和元数据
        for i, vec, meta in zip(ids, vectors, metadata):
            self._data[collection].append({
                "id": i,  # 唯一标识
                "vector": vec,  # 嵌入向量
                "metadata": meta,  # 关联元数据
            })

    async def search(
        self,
        collection: str,
        query_vector: list[float],
        top_k: int = 5,
        filter_expr: str | None = None,
    ) -> list[dict[str, Any]]:
        """使用余弦相似度进行暴力搜索。

        参数:
            collection: 集合名称
            query_vector: 查询向量
            top_k: 返回结果数量
            filter_expr: 不支持过滤（被忽略）

        返回:
            相似度最高 top_k 个条目，按分数降序排列。
        """
        entries = self._data.get(collection, [])
        if not entries:
            return []

        # 余弦相似度计算函数
        def _cosine(a: list[float], b: list[float]) -> float:
            """计算两个向量的余弦相似度。

            余弦相似度 = 点积 / (||a|| * ||b||)
            返回值范围 [-1, 1]，越大表示越相似。

            参数:
                a: 第一个向量
                b: 第二个向量

            返回:
                余弦相似度值，若任一向量为零向量则返回 0.0。
            """
            dot = sum(x * y for x, y in zip(a, b))  # 向量点积
            norm_a = math.sqrt(sum(x * x for x in a))  # a 的 L2 范数
            norm_b = math.sqrt(sum(x * x for x in b))  # b 的 L2 范数
            if norm_a == 0 or norm_b == 0:
                return 0.0  # 零向量返回 0
            return dot / (norm_a * norm_b)

        scored = []
        # 计算每个条目的相似度分数
        for entry in entries:
            score = _cosine(query_vector, entry["vector"])
            scored.append((score, entry))

        # 按相似度分数降序排序
        scored.sort(key=lambda x: x[0], reverse=True)
        # 格式化返回结果，截取 top_k 条
        return [
            {"id": e["id"], "score": s, "metadata": e["metadata"]}
            for s, e in scored[:top_k]
        ]

    async def delete(self, collection: str, ids: list[str]) -> None:
        """根据 ID 列表批量删除向量条目。

        参数:
            collection: 集合名称
            ids: 要删除的向量 ID 列表
        """
        if collection not in self._data:
            return  # 集合不存在则跳过
        # 过滤掉 ID 在 ids 列表中的条目
        self._data[collection] = [
            e for e in self._data[collection] if e["id"] not in ids
        ]

    async def close(self) -> None:
        """释放资源，清空所有内存数据。"""
        self._data.clear()