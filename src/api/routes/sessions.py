"""会话管理端点 —— 提供会话的列表、详情查看、重命名和删除功能。

端点列表：
- GET /sessions: 列出所有会话摘要
- GET /sessions/{session_id}: 获取指定会话的完整详情
- PUT /sessions/{session_id}: 更新会话标题
- DELETE /sessions/{session_id}: 删除指定会话
"""

# APIRouter: 路由分组器
# Depends: 依赖注入
# HTTPException: HTTP 异常类
# Request: 请求对象
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

# AgentRuntime: Agent 运行时实例
from src.agent.runtime import AgentRuntime
# SessionDetailResponse / SessionListResponse / SessionSummary: 会话相关的 Pydantic 模型
from src.api.schemas import SessionDetailResponse, SessionListResponse, SessionSummary

# 创建会话管理路由分组，设置路由前缀和标签
router = APIRouter(prefix="/sessions", tags=["Sessions"])


async def get_agent(request: Request) -> AgentRuntime:
    """FastAPI 依赖项：从应用状态中获取 AgentRuntime 实例。

    Args:
        request: FastAPI 请求对象

    Returns:
        AgentRuntime 实例
    """
    return request.app.state.agent


@router.get("", response_model=SessionListResponse)
async def list_sessions(agent: AgentRuntime = Depends(get_agent)):
    """列出所有会话摘要。

    返回所有会话的基本信息，不包含完整的消息历史，
    适用于会话选择器界面。每个会话包含 ID、创建时间、状态和消息计数。

    Args:
        agent: Agent 运行时实例（依赖注入）

    Returns:
        SessionListResponse: 会话摘要列表
    """
    # 通过会话存储获取所有会话的基本信息
    sessions = await agent.session_store.alist_sessions()
    summaries = []
    for s in sessions:
        messages = s.get("messages", [])
        summaries.append(SessionSummary(
            session_id=s.get("session_id", ""),
            created_at=s.get("created_at", ""),
            status=s.get("status", "active"),
            message_count=len(messages) if isinstance(messages, list) else 0,
            title=s.get("title", ""),
        ))
    return SessionListResponse(sessions=summaries)


@router.get("/{session_id}", response_model=SessionDetailResponse)
async def get_session(session_id: str, agent: AgentRuntime = Depends(get_agent)):
    """获取指定会话的完整详情。

    返回包括所有消息历史、性能指标等完整信息，
    适用于会话详情查看和上下文恢复。

    Args:
        session_id: 会话唯一标识（URL 路径参数）
        agent: Agent 运行时实例（依赖注入）

    Returns:
        SessionDetailResponse: 会话完整信息

    Raises:
        HTTPException(404): 会话不存在
    """
    # 从会话存储中按 ID 获取会话对象
    session = await agent.session_store.aget(session_id)
    if session is None:
        # 会话不存在时返回 404
        raise HTTPException(status_code=404, detail="Session not found")

    # 将会话对象转换为 Pydantic 响应模型
    return SessionDetailResponse(
        session_id=session.session_id,  # 会话 ID
        created_at=session.created_at,  # 创建时间
        updated_at=session.updated_at,  # 最后更新时间
        status=session.status,  # 会话状态
        title=session.title,  # 会话标题
        messages=[m.to_dict() for m in session.messages],  # 消息列表（转为字典）
        metrics=session.metrics,  # 性能指标
    )


@router.delete("/{session_id}")
async def delete_session(session_id: str, agent: AgentRuntime = Depends(get_agent)):
    """删除指定会话及其所有关联的消息历史。

    Args:
        session_id: 会话唯一标识（URL 路径参数）
        agent: Agent 运行时实例（依赖注入）

    Returns:
        dict: 包含删除状态的确认信息

    Raises:
        HTTPException(404): 会话不存在
    """
    # 执行删除操作，返回是否成功
    deleted = await agent.session_store.adelete(session_id)
    if not deleted:
        # 会话不存在或删除失败
        raise HTTPException(status_code=404, detail="Session not found")
    # 返回删除确认
    return {"status": "deleted", "session_id": session_id}


class UpdateSessionRequest(BaseModel):
    """更新会话请求模型。"""
    title: str


@router.put("/{session_id}")
async def update_session(session_id: str, body: UpdateSessionRequest, agent: AgentRuntime = Depends(get_agent)):
    """更新指定会话的标题。

    Args:
        session_id: 会话唯一标识（URL 路径参数）
        body: 更新请求体，包含新标题
        agent: Agent 运行时实例（依赖注入）

    Returns:
        dict: 包含更新状态的确认信息

    Raises:
        HTTPException(404): 会话不存在
    """
    session = await agent.session_store.aget(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    session.title = body.title
    await agent.session_store.asave(session)
    return {"status": "updated", "session_id": session_id, "title": body.title}