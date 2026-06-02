"""rlhf.types - RLHF（基于人类反馈的强化学习）类型定义。

定义了人类反馈收集系统所需的核心数据类型：
- RatingType: 评分方式（点赞/星级/对比/自由文本）
- FeedbackStatus: 反馈状态（待审核/已审核/已归档）
- Rating: 单次评分记录
- Feedback: 完整的反馈记录（关联到具体的 Agent 交互）
- PreferencePair: 偏好对比对（用于 DPO/RLHF 训练）
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class RatingType(str, Enum):
    """评分方式枚举。

    - THUMBS: 点赞/点踩（二元评价）
    - STARS: 1-5 星评分
    - PAIRWISE: A/B 对比选择
    - FREE_TEXT: 自由文本反馈
    """
    THUMBS = "thumbs"           # 点赞/点踩
    STARS = "stars"             # 1-5 星评分
    PAIRWISE = "pairwise"       # A 或 B 偏好选择
    FREE_TEXT = "free_text"     # 开放式文字反馈


class FeedbackStatus(str, Enum):
    """反馈审核状态枚举。

    - PENDING: 待审核（新提交的反馈）
    - REVIEWED: 已审核（经过人工或自动审核确认）
    - ARCHIVED: 已归档（不再用于训练）
    """
    PENDING = "pending"
    REVIEWED = "reviewed"
    ARCHIVED = "archived"


@dataclass
class Rating:
    """单次评分记录 —— 对一条 Agent 响应的评价。

    Attributes:
        rating_type: 评分类型。
        score: 数值评分。星级评分时 1.0-5.0，点赞时 1.0=赞/0.0=踩。
        preferred_index: 对比选择时偏好项的索引（0 或 1）。
        comment: 用户文字评语。
        tags: 用户标签，如 ["helpful", "concise", "incorrect"]。
    """

    rating_type: RatingType = RatingType.STARS
    score: float | None = None          # 数值评分：星级 1.0-5.0，点赞 1.0=赞/0.0=踩
    preferred_index: int | None = None   # 对比选择：0 表示偏好第一项，1 表示偏好第二项
    comment: str = ""                    # 用户评语
    tags: list[str] = field(default_factory=list)  # 标签，如 ["有帮助", "简洁", "错误"]

    def to_dict(self) -> dict[str, Any]:
        """将评分序列化为字典（用于 JSON 存储）。"""
        d: dict[str, Any] = {"rating_type": self.rating_type.value}
        if self.score is not None:
            d["score"] = self.score
        if self.preferred_index is not None:
            d["preferred_index"] = self.preferred_index
        if self.comment:
            d["comment"] = self.comment
        if self.tags:
            d["tags"] = self.tags
        return d

    @classmethod
    def thumbs_up(cls, comment: str = "") -> "Rating":
        """创建点赞评分。

        Args:
            comment: 可选的文字说明。

        Returns:
            点赞评分（score=1.0）。
        """
        return cls(rating_type=RatingType.THUMBS, score=1.0, comment=comment)

    @classmethod
    def thumbs_down(cls, comment: str = "") -> "Rating":
        """创建点踩评分。

        Args:
            comment: 可选的文字说明。

        Returns:
            点踩评分（score=0.0）。
        """
        return cls(rating_type=RatingType.THUMBS, score=0.0, comment=comment)

    @classmethod
    def stars(cls, score: float, comment: str = "") -> "Rating":
        """创建星级评分 —— 自动限制在 1.0~5.0 范围内。

        Args:
            score: 评分值，自动钳制到 [1.0, 5.0]。
            comment: 可选的文字说明。

        Returns:
            星级评分。
        """
        return cls(rating_type=RatingType.STARS, score=max(1.0, min(5.0, score)), comment=comment)

    @classmethod
    def pairwise(cls, preferred_index: int, comment: str = "") -> "Rating":
        """创建对比选择评分。

        Args:
            preferred_index: 偏好项的索引（0=偏好A, 1=偏好B）。
            comment: 可选的文字说明。

        Returns:
            对比选择评分。
        """
        return cls(rating_type=RatingType.PAIRWISE, preferred_index=preferred_index, comment=comment)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Rating":
        """从字典反序列化创建 Rating。

        Args:
            data: 包含评分数据的字典。

        Returns:
            Rating 实例。
        """
        return cls(
            rating_type=RatingType(data.get("rating_type", "stars")),
            score=data.get("score"),
            preferred_index=data.get("preferred_index"),
            comment=data.get("comment", ""),
            tags=data.get("tags", []),
        )


@dataclass
class Feedback:
    """完整的反馈记录 —— 关联到一次具体的 Agent 交互。

    包含用户原始问题、Agent 完整响应、评分以及执行上下文指标
    （迭代次数、工具调用、Token 消耗、延迟等）。

    Attributes:
        id: 反馈记录唯一 ID（16 位 hex）。
        session_id: 会话 ID。
        message_id: 消息唯一 ID（关联到具体交互轮次）。
        user_query: 用户的原始问题。
        agent_response: Agent 的完整响应。
        rating: 用户评分。
        agent_iterations: Agent 执行的 ReAct 迭代次数。
        tool_calls: 工具调用记录列表。
        tokens_used: 消耗的 Token 总数。
        latency_ms: 总响应延迟（毫秒）。
        model: 使用的 LLM 模型。
        status: 反馈审核状态。
        reviewer_id: 审核人 ID。
        created_at: 反馈创建时间（ISO 8601）。
        metadata: 扩展元数据。
    """

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])  # 16 位随机 hex ID
    session_id: str = ""
    message_id: str = ""                  # 具体消息的唯一 ID
    user_query: str = ""                  # 用户原始问题
    agent_response: str = ""              # Agent 完整响应
    rating: Rating = field(default_factory=Rating)
    agent_iterations: int = 0             # ReAct 迭代次数
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # 工具调用记录
    tokens_used: int = 0                  # 总 Token 数
    latency_ms: float = 0.0               # 延迟（毫秒）
    model: str = ""                       # LLM 模型名称
    status: FeedbackStatus = FeedbackStatus.PENDING  # 审核状态
    reviewer_id: str = ""                 # 审核人
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())  # ISO 时间戳
    metadata: dict[str, Any] = field(default_factory=dict)  # 扩展元数据

    def to_dict(self) -> dict[str, Any]:
        """将反馈序列化为字典（用于 JSON 存储）。"""
        return {
            "id": self.id,
            "session_id": self.session_id,
            "message_id": self.message_id,
            "user_query": self.user_query,
            "agent_response": self.agent_response,
            "rating": self.rating.to_dict(),
            "agent_iterations": self.agent_iterations,
            "tool_calls": self.tool_calls,
            "tokens_used": self.tokens_used,
            "latency_ms": self.latency_ms,
            "model": self.model,
            "status": self.status.value,
            "reviewer_id": self.reviewer_id,
            "created_at": self.created_at,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Feedback":
        """从字典反序列化创建 Feedback。

        Args:
            data: 包含反馈数据的字典。

        Returns:
            Feedback 实例。
        """
        return cls(
            id=data.get("id", ""),
            session_id=data.get("session_id", ""),
            message_id=data.get("message_id", ""),
            user_query=data.get("user_query", ""),
            agent_response=data.get("agent_response", ""),
            rating=Rating.from_dict(data.get("rating", {})),
            agent_iterations=data.get("agent_iterations", 0),
            tool_calls=data.get("tool_calls", []),
            tokens_used=data.get("tokens_used", 0),
            latency_ms=data.get("latency_ms", 0.0),
            model=data.get("model", ""),
            status=FeedbackStatus(data.get("status", "pending")),
            reviewer_id=data.get("reviewer_id", ""),
            created_at=data.get("created_at", ""),
            metadata=data.get("metadata", {}),
        )


@dataclass
class PreferencePair:
    """偏好对比对 —— 用于 DPO（Direct Preference Optimization）训练。

    包含一个 prompt 的两个不同响应，其中一个被标记为偏好（chosen），
    另一个为非偏好（rejected）。这是 RLHF 训练数据的基本单元。

    Attributes:
        prompt: 用户的原始问题/输入。
        chosen: 被选择为更好的响应。
        rejected: 被标记为较差的响应。
        chosen_score: 优选响应的评分。
        rejected_score: 较差响应的评分。
        source: 数据来源（"human_feedback" | "synthetic"）。
        metadata: 扩展元数据（如 session_id、score_delta 等）。
    """

    prompt: str                           # 用户原始问题
    chosen: str                           # 偏好（更好）的响应
    rejected: str                         # 被拒绝（更差）的响应
    chosen_score: float = 0.0             # 优选响应的评分
    rejected_score: float = 0.0           # 较差响应的评分
    source: str = "human_feedback"        # 数据来源标识
    metadata: dict[str, Any] = field(default_factory=dict)  # 扩展元数据

    def to_dict(self) -> dict[str, Any]:
        """将偏好对序列化为字典。"""
        return {
            "prompt": self.prompt,
            "chosen": self.chosen,
            "rejected": self.rejected,
            "chosen_score": self.chosen_score,
            "rejected_score": self.rejected_score,
            "source": self.source,
            "metadata": self.metadata,
        }