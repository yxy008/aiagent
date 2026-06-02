"""工具查询端点 —— 提供系统中所有可用工具的列表。

端点列表：
- GET /tools: 列出所有可用工具及其描述和参数信息
"""

# APIRouter: 路由分组器
# Depends: 依赖注入
# Request: 请求对象
from fastapi import APIRouter, Depends, Request

# AgentRuntime: Agent 运行时实例
from src.agent.runtime import AgentRuntime
# ToolInfo / ToolListResponse: 工具相关的 Pydantic 模型
from src.api.schemas import ToolInfo, ToolListResponse

# 创建工具查询路由分组，设置路由前缀和标签
router = APIRouter(prefix="/tools", tags=["Tools"])


async def get_agent(request: Request) -> AgentRuntime:
    """FastAPI 依赖项：从应用状态中获取 AgentRuntime 实例。

    Args:
        request: FastAPI 请求对象

    Returns:
        AgentRuntime 实例
    """
    return request.app.state.agent


@router.get("", response_model=ToolListResponse)
async def list_tools(agent: AgentRuntime = Depends(get_agent)):
    """列出系统中所有可用的工具。

    返回每个工具的名称、描述、参数定义和分类信息，
    供客户端或前端界面展示工具能力面板。

    Args:
        agent: Agent 运行时实例（依赖注入）

    Returns:
        ToolListResponse: 包含所有工具信息的列表
    """
    # 通过 Agent 运行时获取工具列表
    tools = agent.list_tools()
    # 将原始工具数据转换为 Pydantic 模型列表
    return ToolListResponse(tools=[ToolInfo(**t) for t in tools])