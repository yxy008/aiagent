"""多 Agent 协作端点 -- 提供多 Agent 编排执行。

端点列表：
- GET /multi-agent/agents: 获取可用 Agent 列表
- POST /multi-agent/execute: 执行多 Agent 协作任务
"""

from fastapi import APIRouter, Depends, Request, HTTPException
from pydantic import BaseModel, Field
from typing import Any

from src.agent.runtime import AgentRuntime

router = APIRouter(prefix="/multi-agent", tags=["Multi-Agent"])


async def get_agent(request: Request) -> AgentRuntime:
    return request.app.state.agent


class MultiAgentExecuteRequest(BaseModel):
    goal: str = Field(..., description="任务目标描述")
    session_id: str | None = Field(None, description="会话 ID")


@router.get("/agents")
async def list_agents(agent: AgentRuntime = Depends(get_agent)):
    """获取可用 Agent 列表。"""
    orchestrator = getattr(agent, "_orchestrator", None)
    if not orchestrator:
        return {"agents": [], "available": False}

    try:
        agents = orchestrator.get_available_agents()
        return {"agents": agents, "available": True}
    except Exception as e:
        return {"agents": [], "available": False, "error": str(e)}


@router.post("/execute")
async def execute_multi_agent(
    body: MultiAgentExecuteRequest,
    agent: AgentRuntime = Depends(get_agent),
):
    """执行多 Agent 协作任务。"""
    orchestrator = getattr(agent, "_orchestrator", None)
    if not orchestrator:
        raise HTTPException(status_code=501, detail="多 Agent 协作功能未启用")

    try:
        result = await orchestrator.execute(
            goal=body.goal,
            session_id=body.session_id,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
