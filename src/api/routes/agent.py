"""Agent 对话端点 —— 与 Agent 进行交互的核心 API。

提供两个主要端点：
- POST /agent/chat：非流式对话，等待 Agent 完成全部推理后返回完整结果
- POST /agent/chat/stream：流式对话，通过 SSE 实时推送 Agent 的推理过程
"""

# APIRouter: 路由分组器，用于定义 REST API 端点
# Depends: FastAPI 依赖注入机制
# HTTPException: HTTP 异常类
# Request: 请求对象（用于从 app.state 获取 Agent 实例）
from fastapi import APIRouter, Depends, HTTPException, Request
# EventSourceResponse: SSE 流式响应包装类
from sse_starlette.sse import EventSourceResponse

# AgentRuntime: Agent 运行时实例，封装 LLM 调用、工具执行、会话管理
from src.agent.runtime import AgentRuntime, get_runtime
# ChatRequest/ChatResponse: 对话请求和响应的 Pydantic 模型
from src.api.schemas import ChatRequest, ChatResponse, ToolConfigResponse, ToolConfigUpdateRequest, ToolConfigUpdateResponse
# StreamEmitter: SSE 事件发射器，将 ReAct 循环转换为事件流
from src.api.streaming import StreamEmitter

# 创建 Agent 路由分组，设置路由前缀和 OpenAPI 标签
router = APIRouter(prefix="/agent", tags=["Agent"])


async def get_agent(request: Request) -> AgentRuntime:
    """FastAPI 依赖项：从应用状态中获取 AgentRuntime 实例。

    所有 Agent 相关路由通过 Depends(get_agent) 注入 Agent 运行时，
    避免了在每个端点中重复获取逻辑。

    Args:
        request: FastAPI 请求对象，通过 request.app.state 访问应用状态

    Returns:
        AgentRuntime 实例
    """
    return request.app.state.agent


@router.post("/chat", response_model=ChatResponse)
async def chat(
    body: ChatRequest,  # 请求体，由 Pydantic 自动校验
    agent: AgentRuntime = Depends(get_agent),  # 通过依赖注入获取 Agent 实例
) -> ChatResponse:
    """非流式对话：发送消息并等待 Agent 完成 ReAct 循环后返回完整结果。

    如果请求中设置了 stream=True，此端点会返回 400 错误，
    引导客户端使用 /agent/chat/stream 端点进行流式请求。

    Args:
        body: 对话请求，包含消息文本、会话 ID、历史记录等
        agent: Agent 运行时实例（依赖注入）

    Returns:
        ChatResponse: 包含最终回复、迭代次数、工具调用记录等

    Raises:
        HTTPException(400): 请求了流式模式但使用了非流式端点
        HTTPException(500): Agent 推理过程中发生错误
    """
    # 如果客户端设置了 stream=True 但访问了非流式端点，返回错误提示
    if body.stream:
        raise HTTPException(
            status_code=400,
            detail="Use /agent/chat/stream for streaming responses.",
        )

    try:
        print(f"[TRACE][api] POST /agent/chat | 消息={body.message[:80]} | session_id={body.session_id}")
        if body.history:
            result = await agent.chat_with_history(body.message, body.history)
        else:
            result = await agent.chat(body.message, session_id=body.session_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Agent error: {e}")

    return ChatResponse(
        message_id=result.get("message_id", ""),
        session_id=result["session_id"],
        response=result["response"],
        iterations=result["iterations"],
        tool_calls=result.get("tool_calls", []),
        tokens=result.get("tokens", {}),
        errors=result.get("errors", []),
        system_prompt=result.get("system_prompt"),
        rounds=result.get("rounds"),
        messages_context=result.get("messages_context"),
        final_prompt_type=result.get("final_prompt_type"),
    )


@router.post("/chat/stream")
async def chat_stream(
    body: ChatRequest,
    agent: AgentRuntime = Depends(get_agent),
):
    """流式对话：发送消息并通过 SSE 实时推送 Agent 的 ReAct 推理过程。

    SSE 事件类型：
        - start: 推理开始，包含 session_id 和消息
        - think_start: 每轮思考开始，包含当前迭代次数
        - tool_call: Agent 决定调用某个工具
        - tool_result: 工具执行结果
        - text_token: 逐 Token 输出文本（如果 LLM 支持）
        - done: 推理完成，包含最终回复
        - error: 发生错误

    Args:
        body: 对话请求
        agent: Agent 运行时实例（依赖注入）

    Returns:
        EventSourceResponse: SSE 流式响应，客户端可通过 EventSource API 消费
    """
    emitter = StreamEmitter()  # 创建 SSE 事件发射器
    return EventSourceResponse(
        # 启动异步生成器，逐事件推送 Agent 推理过程
        emitter.stream_agent_response(agent, body.message, body.session_id)
    )


@router.get("/tools/config", response_model=ToolConfigResponse)
async def get_tool_config(
    agent: AgentRuntime = Depends(get_agent),
) -> ToolConfigResponse:
    """获取所有工具的启停配置。

    返回每个工具的 enabled（用户是否启用）和 available（是否可用）状态。
    """
    tools = agent.get_tool_config_info()
    return ToolConfigResponse(tools=tools)


@router.put("/tools/config", response_model=ToolConfigUpdateResponse)
async def update_tool_config(
    body: ToolConfigUpdateRequest,
    agent: AgentRuntime = Depends(get_agent),
) -> ToolConfigUpdateResponse:
    """批量更新工具启停状态。

    只更新请求中包含的工具，未包含的工具保持不变。
    更新后立即动态注册/注销工具，无需重启服务。
    """
    updated = []
    for tool_name, enabled in body.tools.items():
        if agent.toggle_tool(tool_name, enabled):
            updated.append(tool_name)
    return ToolConfigUpdateResponse(success=True, updated=updated)