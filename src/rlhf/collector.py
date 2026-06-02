"""rlhf.collector - 人类反馈收集器。

FeedbackCollector 是 RLHF 系统的核心组件，负责：
1. 在 Agent 每次响应后捕获交互上下文（用户问题、响应、执行指标）
2. 接收用户评分（点赞/星级/对比/自由文本）
3. 将完整反馈记录持久化到可插拔存储后端

工作流程：
  Agent 响应 → capture_context() → 用户评分 → rate() → 存储

支持两种使用方式：
1. 两步式：先 capture_context 捕获上下文，稍后 rate 评分
2. 一步式：直接 submit_feedback 提交完整反馈
"""

from __future__ import annotations

import uuid
from typing import Any

import structlog

from src.rlhf.types import Feedback, Rating, RatingType, FeedbackStatus
from src.rlhf.stores.base import RLHFStore

logger = structlog.get_logger(__name__)


class FeedbackCollector:
    """收集和管理 Agent 响应的人类反馈。

    典型用法:
        collector = FeedbackCollector(store)

        # Agent 响应后捕获上下文
        context = collector.capture_context(
            session_id="abc",
            user_query="今天天气如何？",
            agent_response="今天 22°C 晴天...",
            agent_iterations=2,
            tool_calls=[...],
            tokens_used=500,
            latency_ms=1200,
            model="gpt-4o",
        )

        # 用户稍后评分
        collector.rate(context["message_id"], Rating.thumbs_up("回答准确"))

        # 或直接提交完整反馈
        collector.submit_feedback(
            session_id="abc",
            user_query="...",
            agent_response="...",
            rating=Rating.stars(4.5, "不错，但可以更详细"),
        )

    Attributes:
        store: RLHF 存储后端实例。
        _contexts: 内存中的上下文缓存（message_id → 上下文字典）。
    """

    def __init__(self, store: RLHFStore):
        self.store = store  # 可插拔的 RLHF 存储后端
        self._contexts: dict[str, dict[str, Any]] = {}  # 临时上下文缓存

    def capture_context(
        self,
        session_id: str,
        user_query: str,
        agent_response: str,
        agent_iterations: int = 0,
        tool_calls: list[dict[str, Any]] | None = None,
        tokens_used: int = 0,
        latency_ms: float = 0.0,
        model: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """在 Agent 生成响应后立即捕获交互上下文。

        此方法应在 Agent 每次生成响应后立即调用，
        将上下文暂存到内存中，等待用户后续评分。

        Args:
            session_id: 会话 ID。
            user_query: 用户原始问题。
            agent_response: Agent 完整响应。
            agent_iterations: ReAct 迭代次数。
            tool_calls: 工具调用记录列表。
            tokens_used: 消耗的 Token 总数。
            latency_ms: 总延迟（毫秒）。
            model: LLM 模型名称。
            metadata: 扩展元数据。

        Returns:
            上下文字典，包含 message_id 用于后续评分。
        """
        message_id = uuid.uuid4().hex[:12]  # 生成 12 位消息 ID

        context = {
            "message_id": message_id,
            "session_id": session_id,
            "user_query": user_query,
            "agent_response": agent_response,
            "agent_iterations": agent_iterations,
            "tool_calls": tool_calls or [],
            "tokens_used": tokens_used,
            "latency_ms": latency_ms,
            "model": model,
            "metadata": metadata or {},
        }

        self._contexts[message_id] = context  # 缓存到内存
        return context

    async def rate(self, message_id: str, rating: Rating) -> Feedback | None:
        """通过 message_id 对之前捕获的 Agent 响应进行评分。

        从内存缓存中查找对应的上下文，合并评分后提交到存储。
        评分后上下文从缓存中移除（一次性使用）。

        Args:
            message_id: capture_context() 返回的消息 ID。
            rating: 用户评分对象。

        Returns:
            完整的 Feedback 对象，message_id 未找到时返回 None。
        """
        context = self._contexts.pop(message_id, None)  # 取出并移除
        if context is None:
            logger.warning("rlhf.unknown_message_id", message_id=message_id)
            return None

        return await self.submit_feedback(
            session_id=context["session_id"],
            user_query=context["user_query"],
            agent_response=context["agent_response"],
            rating=rating,
            agent_iterations=context["agent_iterations"],
            tool_calls=context["tool_calls"],
            tokens_used=context["tokens_used"],
            latency_ms=context["latency_ms"],
            model=context["model"],
            message_id=message_id,
            metadata=context["metadata"],
        )

    async def submit_feedback(
        self,
        session_id: str,
        user_query: str,
        agent_response: str,
        rating: Rating,
        agent_iterations: int = 0,
        tool_calls: list[dict[str, Any]] | None = None,
        tokens_used: int = 0,
        latency_ms: float = 0.0,
        model: str = "",
        message_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> Feedback:
        """直接提交完整反馈（无需先 capture_context）。

        一步完成反馈的创建和持久化。适用于用户评分信息
        与交互上下文同时可用的场景。

        Args:
            session_id: 会话 ID。
            user_query: 用户原始问题。
            agent_response: Agent 完整响应。
            rating: 用户评分。
            agent_iterations: ReAct 迭代次数。
            tool_calls: 工具调用记录列表。
            tokens_used: Token 消耗总数。
            latency_ms: 延迟（毫秒）。
            model: LLM 模型名称。
            message_id: 消息 ID（不提供则自动生成）。
            metadata: 扩展元数据。

        Returns:
            创建并已保存的 Feedback 对象。
        """
        feedback = Feedback(
            id=message_id or uuid.uuid4().hex[:12],    # 优先使用传入的 message_id
            session_id=session_id,
            message_id=message_id or uuid.uuid4().hex[:12],
            user_query=user_query,
            agent_response=agent_response,
            rating=rating,
            agent_iterations=agent_iterations,
            tool_calls=tool_calls or [],
            tokens_used=tokens_used,
            latency_ms=latency_ms,
            model=model,
            status=FeedbackStatus.PENDING,  # 新提交的反馈默认为待审核
            metadata=metadata or {},
        )

        await self.store.save(feedback)  # 持久化到存储后端
        logger.info("rlhf.feedback_saved", id=feedback.id, score=rating.score, type=rating.rating_type.value)
        return feedback

    async def compare_pairwise(
        self,
        session_id: str,
        user_query: str,
        response_a: str,
        response_b: str,
        preferred_index: int,
        comment: str = "",
    ) -> tuple[Feedback, Feedback]:
        """提交一次 A/B 对比选择 —— 用户选择偏好 A 或 B。

        会创建两条反馈记录（分别对应 response_a 和 response_b），
        其中：
        - preferred_index=0 → A 获 5 星，B 获 1 星
        - preferred_index=1 → B 获 5 星，A 获 1 星

        Args:
            session_id: 会话 ID。
            user_query: 用户原始问题。
            response_a: 候选响应 A。
            response_b: 候选响应 B。
            preferred_index: 偏好的响应索引（0=A, 1=B）。
            comment: 用户评语。

        Returns:
            包含两条 Feedback 记录的元组。
        """
        rating_a = Rating.pairwise(preferred_index=preferred_index)
        rating_b = Rating.pairwise(preferred_index=preferred_index)

        fb_a = await self.submit_feedback(
            session_id=session_id,
            user_query=user_query,
            agent_response=response_a,
            rating=Rating.stars(5.0 if preferred_index == 0 else 1.0, comment),  # 被选中的给 5 星
            model="pairwise_comparison",
        )
        fb_b = await self.submit_feedback(
            session_id=session_id,
            user_query=user_query,
            agent_response=response_b,
            rating=Rating.stars(5.0 if preferred_index == 1 else 1.0, comment),  # 未被选中的给 1 星
            model="pairwise_comparison",
        )

        return fb_a, fb_b

    async def get_feedback(self, feedback_id: str) -> Feedback | None:
        """按 ID 获取反馈记录。

        Args:
            feedback_id: 反馈记录 ID。

        Returns:
            Feedback 对象或 None。
        """
        return await self.store.get(feedback_id)

    async def query_feedback(
        self,
        session_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Feedback]:
        """查询反馈记录。

        Args:
            session_id: 可选，按会话 ID 过滤。
            status: 可选，按审核状态过滤。
            limit: 返回结果上限。
            offset: 分页偏移。

        Returns:
            匹配的 Feedback 列表。
        """
        return await self.store.query(session_id, status, limit, offset)

    async def get_stats(self) -> dict[str, Any]:
        """获取反馈统计信息。

        Returns:
            统计信息字典（总数、平均分、分布等）。
        """
        return await self.store.stats()