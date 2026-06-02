"""RLHF 反馈端点 —— 收集用户评分、导出偏好数据和查询反馈统计。

端点列表：
- POST /agent/feedback: 提交反馈评分
- GET /agent/feedback/stats: 获取反馈统计信息
- GET /agent/feedback/list: 按条件查询反馈列表
- POST /admin/preferences/export: 导出偏好对数据用于 DPO/RLHF 训练
"""

# APIRouter: 路由分组器
# Depends: 依赖注入
# HTTPException: HTTP 异常类
# Request: 请求对象
from fastapi import APIRouter, Depends, HTTPException, Request

# AgentRuntime: Agent 运行时实例
from src.agent.runtime import AgentRuntime
# 反馈相关请求/响应模型
from src.api.schemas import FeedbackRequest, FeedbackResponse, PreferenceExportRequest
# PreferenceDataset: 偏好数据集构建器，用于 DPO 训练数据导出
from src.rlhf.preference_dataset import PreferenceDataset

# 创建 RLHF 反馈路由分组
router = APIRouter(prefix="/agent", tags=["RLHF Feedback"])


async def get_agent(request: Request) -> AgentRuntime:
    """FastAPI 依赖项：从应用状态中获取 AgentRuntime 实例。

    Args:
        request: FastAPI 请求对象

    Returns:
        AgentRuntime 实例
    """
    return request.app.state.agent


@router.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(
    body: FeedbackRequest,  # 反馈请求（消息 ID、评分类型、分数等）
    agent: AgentRuntime = Depends(get_agent),
) -> FeedbackResponse:
    """提交对 Agent 回复的反馈评分。

    支持三种评分类型：
    - thumbs: 点赞/踩（score: 0-1）
    - stars: 星级评分（score: 1-5）
    - pairwise: 成对比较（preferred_index: 0 或 1）

    这些反馈数据将用于后续的 DPO（Direct Preference Optimization）训练。

    Args:
        body: 反馈请求
        agent: Agent 运行时实例（依赖注入）

    Returns:
        FeedbackResponse: 反馈提交确认信息

    Raises:
        HTTPException(501): RLHF 反馈功能未启用
        HTTPException(404): 被评分的消息不存在
    """
    # 检查反馈收集器是否已配置
    if not agent.feedback_collector:
        raise HTTPException(status_code=501, detail="RLHF feedback is disabled")

    # 调用 Agent 的评分方法
    result = await agent.rate_response(
        message_id=body.message_id,  # 被评分的消息 ID
        rating_type=body.rating_type,  # 评分类型
        score=body.score,  # 评分值
        comment=body.comment,  # 可选的文字评论
        preferred_index=body.preferred_index,  # 成对比较中的偏好索引
    )

    # 如果结果为 None，说明消息不存在
    if result is None:
        raise HTTPException(status_code=404, detail=f"Message not found: {body.message_id}")

    return FeedbackResponse(
        id=result["id"],
        message_id=result["message_id"],
        rating=result["rating"],
        status=result["status"],
    )


@router.get("/feedback/stats")
async def feedback_stats(
    agent: AgentRuntime = Depends(get_agent),
):
    """获取 RLHF 反馈的统计信息。

    返回整体的评分分布、各评分类型的统计等汇总数据。

    Args:
        agent: Agent 运行时实例（依赖注入）

    Returns:
        dict: 反馈统计数据

    Raises:
        HTTPException(501): RLHF 反馈功能未启用
    """
    if not agent.feedback_collector:
        raise HTTPException(status_code=501, detail="RLHF feedback is disabled")

    # 从反馈收集器获取统计信息
    return await agent.feedback_collector.get_stats()


@router.get("/feedback/list")
async def list_feedback(
    session_id: str | None = None,  # 按会话 ID 过滤
    status: str | None = None,  # 按状态过滤（如 "pending", "processed"）
    limit: int = 100,  # 最大返回条数
    offset: int = 0,  # 分页偏移量
    agent: AgentRuntime = Depends(get_agent),
):
    """按条件查询反馈条目列表。

    支持按会话 ID、状态等条件过滤，并提供分页功能。

    Args:
        session_id: 可选，按会话 ID 过滤
        status: 可选，按状态过滤
        limit: 最大返回条数，默认 100
        offset: 分页偏移量，默认 0
        agent: Agent 运行时实例（依赖注入）

    Returns:
        dict: 包含反馈条目列表和数量的字典

    Raises:
        HTTPException(501): RLHF 反馈功能未启用
    """
    if not agent.feedback_collector:
        raise HTTPException(status_code=501, detail="RLHF feedback is disabled")

    # 调用反馈收集器的查询方法
    results = await agent.feedback_collector.query_feedback(
        session_id=session_id,
        status=status,
        limit=limit,
        offset=offset,
    )
    # 返回结果列表和计数
    return {
        "items": [f.to_dict() for f in results],  # 将每个反馈对象转为字典
        "count": len(results),  # 当前批次数量
    }


# ── 管理员偏好数据导出 ──

# 创建 RLHF 管理路由分组
admin_router = APIRouter(prefix="/admin", tags=["RLHF Admin"])


@admin_router.post("/preferences/export")
async def export_preferences(
    body: PreferenceExportRequest,  # 导出请求（格式、输出目录、限制条件）
    agent: AgentRuntime = Depends(get_agent),
):
    """导出偏好对数据，用于 DPO（Direct Preference Optimization）或 RLHF 训练。

    支持的导出格式：
    - huggingface: HuggingFace TRL 库格式
    - openai: OpenAI 微调格式
    - jsonl: 通用 JSON Lines 格式
    - all: 同时导出所有格式

    可以通过 min_score_delta 过滤低质量的对比对，
    确保导出的偏好数据具有足够的区分度。

    Args:
        body: 偏好数据导出请求
        agent: Agent 运行时实例（依赖注入）

    Returns:
        dict: 导出结果，包含生成的文件列表

    Raises:
        HTTPException(501): RLHF 反馈功能未启用
        HTTPException(500): 导出过程异常
    """
    if not agent.feedback_collector:
        raise HTTPException(status_code=501, detail="RLHF feedback is disabled")

    # 创建偏好数据集构建器，传入反馈存储后端
    dataset = PreferenceDataset(agent.feedback_collector.store)

    import asyncio  # 异步 IO
    try:
        # 执行导出，生成各格式的偏好数据文件
        results = await dataset.export_all(
            output_dir=body.output_dir,  # 输出目录
            min_score_delta=body.min_score_delta,  # 最小分数差值过滤
            limit=body.limit,  # 最大偏好对数量
        )
        return {"status": "ok", "files": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Export failed: {e}")