"""安全护栏端点 -- 提供护栏状态查询和检查结果。

端点列表：
- GET /safety/status: 获取安全护栏配置和状态
- POST /safety/check-input: 手动检查输入文本
- POST /safety/check-output: 手动检查输出文本
"""

from fastapi import APIRouter, Depends, Request, HTTPException
from pydantic import BaseModel, Field
from typing import Any

from src.agent.runtime import AgentRuntime

router = APIRouter(prefix="/safety", tags=["Safety"])


async def get_agent(request: Request) -> AgentRuntime:
    return request.app.state.agent


class SafetyCheckRequest(BaseModel):
    text: str = Field(..., description="待检查的文本")


class SafetyCheckResponse(BaseModel):
    passed: bool
    action: str = ""
    reason: str = ""
    sanitized: str | None = None
    guard_name: str = ""
    details: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/status")
async def get_safety_status(agent: AgentRuntime = Depends(get_agent)):
    """获取安全护栏配置和状态。"""
    pipeline = agent.guard_pipeline
    if not pipeline:
        return {
            "enabled": False,
            "input_guards": [],
            "output_guards": [],
        }

    input_guards = []
    for g in pipeline.input_guards:
        input_guards.append({
            "name": g.name,
            "action": str(getattr(g, "action", "block")),
        })

    output_guards = []
    for g in pipeline.output_guards:
        output_guards.append({
            "name": g.name,
            "action": str(getattr(g, "action", "block")),
        })

    return {
        "enabled": True,
        "input_guards": input_guards,
        "output_guards": output_guards,
    }


@router.post("/check-input", response_model=SafetyCheckResponse)
async def check_input(
    body: SafetyCheckRequest,
    agent: AgentRuntime = Depends(get_agent),
):
    """手动检查输入文本。"""
    pipeline = agent.guard_pipeline
    if not pipeline:
        raise HTTPException(status_code=501, detail="安全护栏未启用")

    result = await pipeline.check_input(body.text)
    return SafetyCheckResponse(
        passed=result.passed,
        action=str(result.action),
        reason=result.reason,
        sanitized=result.sanitized,
        guard_name=getattr(result, "guard_name", ""),
    )


@router.post("/check-output", response_model=SafetyCheckResponse)
async def check_output(
    body: SafetyCheckRequest,
    agent: AgentRuntime = Depends(get_agent),
):
    """手动检查输出文本。"""
    pipeline = agent.guard_pipeline
    if not pipeline:
        raise HTTPException(status_code=501, detail="安全护栏未启用")

    result = await pipeline.check_output(body.text)
    return SafetyCheckResponse(
        passed=result.passed,
        action=str(result.action),
        reason=result.reason,
        sanitized=result.sanitized,
        guard_name=getattr(result, "guard_name", ""),
    )
