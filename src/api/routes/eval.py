"""api.routes.eval - 评估相关 HTTP API 路由。

提供 RLHF 反馈收集的 REST 端点，允许通过 HTTP API
提交用户对 Agent 响应的评价。

端点列表：
  POST /api/v1/eval/feedback         - 提交反馈评分
  GET  /api/v1/eval/feedback/{id}    - 获取反馈详情
  GET  /api/v1/eval/feedback/stats   - 获取反馈统计
  GET  /api/v1/eval/feedback/list    - 列出反馈记录
  POST /eval/chat                    - 评估对话（轻量级 Agent 调用）
  GET  /eval/health                  - 评估服务健康检查
"""

from __future__ import annotations

import time
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from src.agent.runtime import AgentRuntime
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


# ==================== 评估对话端点（S004 MCP 契约） ====================

async def _get_agent(request: Request) -> AgentRuntime:
    """从应用状态获取 AgentRuntime 实例（依赖注入）。"""
    return request.app.state.agent


class EvalChatRequest(BaseModel):
    """评估对话请求模型。

    Attributes:
        input: 用户输入文本。
    """
    input: str


class EvalChatResponse(BaseModel):
    """评估对话响应模型。

    Attributes:
        output: Agent 回答文本。
        trace_id: 请求追踪 ID（对应 X-Request-ID）。
        duration_ms: 总耗时（毫秒）。
    """
    output: str
    trace_id: str
    duration_ms: int


class EvalHealthResponse(BaseModel):
    """评估服务健康检查响应模型。

    Attributes:
        model: 当前 LLM 模型名称。
        provider: LLM 提供者类型。
        tools_count: 已注册工具数量。
    """
    model: str
    provider: str
    tools_count: int


@router.post("/chat", response_model=EvalChatResponse, summary="评估对话")
async def eval_chat(
    body: EvalChatRequest,
    request: Request,
    agent: AgentRuntime = Depends(_get_agent),
) -> EvalChatResponse:
    """评估用对话端点 —— 轻量级 Agent 调用。

    与 /agent/chat 的区别：
    - 不携带会话上下文（每次独立调用）
    - 返回简化字段（output/trace_id/duration_ms）
    - 主要用于回归测试和基准评估

    Args:
        body: 请求体，包含 input 字段
        request: FastAPI 请求对象（用于提取 trace_id）
        agent: Agent 运行时实例（依赖注入）

    Returns:
        EvalChatResponse: 包含输出文本、追踪 ID 和耗时
    """
    trace_id = getattr(request.state, "request_id", "")
    start_time = time.monotonic()

    try:
        result = await agent.chat(body.input, session_id=None)
    except Exception as e:
        logger.error("eval.chat_failed", error=str(e), trace_id=trace_id)
        raise HTTPException(status_code=500, detail=f"Agent error: {e}")

    duration_ms = int((time.monotonic() - start_time) * 1000)
    return EvalChatResponse(
        output=result.get("response", ""),
        trace_id=trace_id,
        duration_ms=duration_ms,
    )


@router.get("/health", response_model=EvalHealthResponse, summary="评估服务健康检查")
async def eval_health(
    agent: AgentRuntime = Depends(_get_agent),
) -> EvalHealthResponse:
    """评估服务健康检查端点。

    返回当前 LLM 模型、提供者和已注册工具数量，
    用于评估前的环境自检。

    Args:
        agent: Agent 运行时实例（依赖注入）

    Returns:
        EvalHealthResponse: 模型/提供者/工具数量
    """
    settings = agent.settings
    tools_count = agent.tool_registry.tool_count
    return EvalHealthResponse(
        model=settings.llm_model,
        provider=settings.llm_provider,
        tools_count=tools_count,
    )