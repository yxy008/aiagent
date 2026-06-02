"""长期记忆 — 使用可插拔向量存储后端（Milvus、ChromaDB、内存）。

跨会话的语义记忆系统：会话结束后提取关键事实，通过嵌入向量存储，
在未来的会话中通过语义搜索检索相关记忆，为 Agent 提供历史上下文。
"""

import hashlib
import json
from typing import Any

import structlog

from src.memory.vector_stores.base import VectorStore  # 向量存储后端抽象接口
from src.memory.vector_stores.memory_store import InMemoryVectorStore  # 默认内存向量存储

logger = structlog.get_logger(__name__)  # 结构化日志记录器


# ---- 模块级向量存储管理 ----

# 模块级向量存储实例 — 在启动时通过 init_vector_store() 设置
_vector_store: VectorStore | None = None


def init_vector_store(store: VectorStore) -> None:
    """设置向量存储后端。应在启动时调用一次。

    参数:
        store: 实现了 VectorStore 接口的后端实例（如 MilvusStore、ChromaStore）
    """
    global _vector_store
    _vector_store = store


def _get_store() -> VectorStore:
    """获取当前向量存储实例。如果未显式初始化，默认使用内存向量存储。

    返回:
        当前激活的 VectorStore 实例。
    """
    global _vector_store
    if _vector_store is None:
        _vector_store = InMemoryVectorStore()  # 懒初始化：默认内存存储
    return _vector_store


class LongTermMemory:
    """基于向量搜索的跨会话记忆系统。

    工作流程：
    1. 会话结束后，提取关键事实，生成嵌入向量并存储
    2. 新会话开始时，通过语义搜索检索相关历史记忆
    3. 将检索到的记忆注入系统提示词作为上下文
    """

    def __init__(self):
        """初始化长期记忆系统。

        设置存储集合名称和向量维度。默认使用 OpenAI text-embedding-3-small
        的 1536 维向量空间。
        """
        self._collection = "aiagent_long_term_memories"  # 向量集合名称
        self._embedding_dim = 1536  # 向量维度（与 embedding 模型匹配）
        self._initialized = False  # 初始化标志，避免重复初始化

    async def initialize(self) -> None:
        """初始化向量存储后端（幂等操作）。

        仅在首次调用时执行初始化，后续调用直接返回。
        """
        if self._initialized:
            return  # 已初始化则跳过
        store = _get_store()
        await store.initialize()  # 初始化后端（如创建集合、连接数据库等）
        self._initialized = True
        logger.info("long_term_memory.initialized")

    async def store(
        self,
        user_id: str,
        content: str,
        metadata: dict[str, Any] | None = None,  # 附加元数据（标签、来源等）
        embedding: list[float] | None = None,  # 外部提供的嵌入向量（可选）
    ) -> None:
        """存储一条记忆及其向量嵌入。

        如果未提供 embedding，则使用 SHA-256 哈希生成占位向量。
        在生产环境中，embedding 应由嵌入模型（如 text-embedding-3-small）生成。

        参数:
            user_id: 关联的用户 ID
            content: 记忆内容文本
            metadata: 附加的元数据字典
            embedding: 预计算的嵌入向量，如果为 None 则生成占位向量
        """
        await self.initialize()
        store = _get_store()

        # 使用 MD5 生成唯一记忆 ID（取前 20 位）
        memory_id = hashlib.md5(
            f"{user_id}:{content}:{json.dumps(metadata or {})}".encode()
        ).hexdigest()[:20]

        # 占位嵌入向量 — 生产环境应使用 OpenAI 或其他嵌入 API
        if embedding is None:
            import hashlib as hlib
            hash_bytes = hlib.sha256(content.encode()).digest()  # SHA-256 哈希
            embedding = [
                (hash_bytes[i % len(hash_bytes)] / 255.0)  # 归一化到 [0, 1]
                for i in range(min(self._embedding_dim, 256))
            ]
            # 如果维度不足，用 0 填充到目标维度
            if len(embedding) < self._embedding_dim:
                embedding.extend([0.0] * (self._embedding_dim - len(embedding)))

        # 构建完整元数据，合并 user_id 和 content
        full_meta = {
            "user_id": user_id,
            "content": content,
            **(metadata or {}),
        }

        # 执行向量插入/更新
        await store.upsert(
            collection=self._collection,
            ids=[memory_id],
            vectors=[embedding],
            metadata=[full_meta],
        )

    async def retrieve(
        self,
        user_id: str,
        query: str,
        top_k: int = 5,  # 返回最相似的 top_k 条记忆
        embedding: list[float] | None = None,
    ) -> list[dict[str, Any]]:
        """检索与查询最相关的用户记忆。

        使用语义搜索在向量空间中查找最相似的记忆条目。

        参数:
            user_id: 用户 ID，用于过滤仅属于该用户的记忆
            query: 查询文本，用于语义匹配
            top_k: 返回最相关记忆的数量
            embedding: 查询的嵌入向量，如果为 None 则生成占位向量

        返回:
            记忆列表，每项包含 content（内容）、score（相似度分数）和 metadata（元数据）。
        """
        await self.initialize()
        store = _get_store()

        # 生成查询的占位嵌入向量（生产环境应使用嵌入模型）
        if embedding is None:
            import hashlib as hlib
            hash_bytes = hlib.sha256(query.encode()).digest()
            embedding = [
                (hash_bytes[i % len(hash_bytes)] / 255.0)
                for i in range(min(self._embedding_dim, 256))
            ]
            if len(embedding) < self._embedding_dim:
                embedding.extend([0.0] * (self._embedding_dim - len(embedding)))

        # 构建过滤条件：仅检索指定用户的记忆
        filter_expr = f'user_id == "{user_id}"' if user_id else None

        # 执行向量搜索
        results = await store.search(
            collection=self._collection,
            query_vector=embedding,
            top_k=top_k,
            filter_expr=filter_expr,
        )

        # 格式化搜索结果
        return [
            {
                "content": r.get("metadata", {}).get("content", ""),
                "score": r.get("score", 0),  # 相似度分数
                "metadata": r.get("metadata", {}),
            }
            for r in results
        ]

    async def format_context(self, user_id: str, query: str) -> str:
        """检索记忆并格式化为系统提示词语境。

        从长期记忆中检索与当前查询最相关的历史信息，格式化为可注入系统提示词的文本。

        参数:
            user_id: 用户 ID
            query: 当前查询文本

        返回:
            格式化的上下文字符串，如果没有相关记忆则返回空字符串。
        """
        memories = await self.retrieve(user_id, query, top_k=3)  # 获取最相关的 3 条记忆
        if not memories:
            return ""

        lines = ["Relevant context from previous conversations:"]
        for mem in memories:
            content = mem.get("content", "")[:300]  # 截取前 300 字符
            score = mem.get("score", 0)  # 相似度分数
            if content and score > 0.1:  # 过滤低相关度记忆（阈值 0.1）
                lines.append(f"  - {content}")
        # 有记忆内容才返回（line 数 > 1 表示除了标题行外还有实际记忆）
        return "\n".join(lines) if len(lines) > 1 else ""


# 全局长期记忆实例 — 单例模式
_long_term_memory: LongTermMemory | None = None


def get_long_term_memory() -> LongTermMemory:
    """获取全局 LongTermMemory 实例（单例模式）。

    首次调用时自动创建实例，后续调用返回同一实例。

    返回:
        全局 LongTermMemory 实例。
    """
    global _long_term_memory
    if _long_term_memory is None:
        _long_term_memory = LongTermMemory()  # 懒加载初始化
    return _long_term_memory