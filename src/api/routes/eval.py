"""api.routes.eval - 评估相关 HTTP API 路由。

提供 RLHF 反馈收集的 REST 端点，允许通过 HTTP API
提交用户对 Agent 响应的评价。

端点列表：
  POST /api/v1/eval/feedback         - 提交反馈评分
  GET  /api/v1/eval/feedback/{id}    - 获取反馈详情
  GET  /api/v1/eval/feedback/stats   - 获取反馈统计
  GET  /api/v1/eval/feedback/list    - 列出反馈记录
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.rlhf.collector import FeedbackCollector
from src.rlhf.types import Rating, RatingType
from src.rlhf.stores.memory_store import InMemoryRLHFStore

import structlog

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/eval", tags=["eval"])

# 创建评估用的反馈收集器 —— 使用内存存储
store = InMemoryRLHFStore()
collector = FeedbackCollector(store)


# ==================== 请求体模型 ====================

class FeedbackRequest(BaseModel):
    """提交反馈的请求体模型。

    Attributes:
        session_id: 会话 ID。
        user_query: 用户原始问题。
        agent_response: Agent 完整响应。
        rating_type: 评分类型 —— "thumbs" | "stars" | "free_text"。
        score: 数值评分（thumbs: 1.0/0.0, stars: 1.0-5.0）。
        comment: 文字评语（可选）。
        tags: 标签列表（可选）。
        agent_iterations: ReAct 迭代次数（可选）。
        tool_calls: 工具调用记录（可选）。
        tokens_used: Token 消耗（可选）。
        latency_ms: 延迟毫秒数（可选）。
        model: 模型名称（可选）。
    """
    session_id: str
    user_query: str
    agent_response: str
    rating_type: str = "stars"
    score: float | None = None
    comment: str = ""
    tags: list[str] = []
    agent_iterations: int = 0
    tool_calls: list[dict] = []
    tokens_used: int = 0
    latency_ms: float = 0.0
    model: str = ""


# ==================== 路由 ====================

@router.post("/feedback", summary="提交 Agent 响应反馈")
async def submit_feedback(req: FeedbackRequest):
    """提交对 Agent 响应的用户评分。

    请求示例：
        {
            "session_id": "abc123",
            "user_query": "今天天气如何？",
            "agent_response": "今日晴天，气温 22-28 度...",
            "rating_type": "stars",
            "score": 4.5,
            "comment": "回答准确但还可以更详细"
        }

    返回：完整的反馈记录（含生成的 ID、状态等字段）。
    """
    # 根据评分类型构造 Rating 对象
    rating = Rating(
        rating_type=RatingType(req.rating_type),
        score=req.score,
        comment=req.comment,
        tags=req.tags,
    )

    feedback = await collector.submit_feedback(
        session_id=req.session_id,
        user_query=req.user_query,
        agent_response=req.agent_response,
        rating=rating,
        agent_iterations=req.agent_iterations,
        tool_calls=req.tool_calls,
        tokens_used=req.tokens_used,
        latency_ms=req.latency_ms,
        model=req.model,
    )
    return feedback.to_dict()


@router.get("/feedback/{feedback_id}", summary="按 ID 获取反馈详情")
async def get_feedback(feedback_id: str):
    """获取指定 ID 的反馈记录的完整信息。

    Args:
        feedback_id: 反馈记录 ID。
    """
    f = await collector.get_feedback(feedback_id)
    if f is None:
        raise HTTPException(status_code=404, detail="Feedback not found")
    return f.to_dict()


@router.get("/feedback/stats", summary="获取反馈统计信息")
async def get_feedback_stats():
    """获取所有反馈的聚合统计信息。

    返回：
        {
            "total_feedback": 42,
            "average_score": 4.2,
            "score_distribution": {"1": 0, "2": 2, "3": 8, "4": 15, "5": 17},
            "thumbs_up": 38,
            "thumbs_down": 4,
            "pending_review": 12,
            "sessions_with_feedback": 8
        }
    """
    return await collector.get_stats()


@router.get("/feedback/list", summary="列出反馈记录（可分页过滤）")
async def list_feedback(
    session_id: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
):
    """查询反馈记录列表。

    可选过滤参数：
    - session_id: 按会话过滤
    - status: 按审核状态过滤（pending/reviewed/archived）
    - limit/offset: 分页控制

    返回：Feedback 字典列表。
    """
    results = await collector.query_feedback(
        session_id=session_id,
        status=status,
        limit=limit,
        offset=offset,
    )
    return [f.to_dict() for f in results]