"""MCP 服务器管理端点 -- 提供 MCP 服务器的增删改查、连接/断开、工具管理。

端点列表：
- GET /mcp/servers: 列出所有 MCP 服务器及状态
- POST /mcp/servers: 添加 MCP 服务器
- PUT /mcp/servers/{server_id}: 更新 MCP 服务器配置
- DELETE /mcp/servers/{server_id}: 删除 MCP 服务器
- POST /mcp/servers/{server_id}/connect: 连接 MCP 服务器
- POST /mcp/servers/{server_id}/disconnect: 断开 MCP 服务器
- GET /mcp/servers/{server_id}/tools: 获取服务器工具列表
- PUT /mcp/servers/{server_id}/tools/{tool_name}/toggle: 启停远程工具
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from typing import Any

from src.agent.runtime import AgentRuntime

router = APIRouter(prefix="/mcp", tags=["MCP"])


async def get_agent(request: Request) -> AgentRuntime:
    """从应用状态中获取 AgentRuntime 实例。"""
    return request.app.state.agent


class MCPServerCreateRequest(BaseModel):
    """MCP 服务器创建请求。"""
    name: str = Field(..., description="服务器显示名称")
    transport: str = Field("stdio", description="传输方式: stdio / http_sse / websocket")
    command: str = Field("", description="stdio 模式可执行文件路径")
    args: list[str] = Field(default_factory=list, description="stdio 模式命令行参数")
    env: dict[str, str] = Field(default_factory=dict, description="stdio 模式环境变量")
    url: str = Field("", description="http_sse/websocket 模式服务器 URL（如 http://localhost:9000 或 ws://localhost:9001/ws）")
    namespace: str = Field("", description="工具命名空间前缀")
    enabled: bool = Field(True, description="是否启用")
    auto_reconnect: bool = Field(True, description="是否自动重连")
    max_reconnect_attempts: int = Field(5, description="最大重连次数")
    description: str = Field("", description="服务器描述")


class MCPServerUpdateRequest(BaseModel):
    """MCP 服务器更新请求。"""
    name: str | None = Field(None, description="服务器显示名称")
    transport: str | None = Field(None, description="传输方式")
    command: str | None = Field(None, description="可执行文件路径")
    args: list[str] | None = Field(None, description="命令行参数")
    env: dict[str, str] | None = Field(None, description="环境变量")
    url: str | None = Field(None, description="服务器 URL")
    namespace: str | None = Field(None, description="命名空间")
    enabled: bool | None = Field(None, description="是否启用")
    auto_reconnect: bool | None = Field(None, description="是否自动重连")
    max_reconnect_attempts: int | None = Field(None, description="最大重连次数")
    description: str | None = Field(None, description="服务器描述")


class MCPToolToggleRequest(BaseModel):
    """远程工具启停请求。"""
    enabled: bool = Field(..., description="是否启用")


@router.get("/servers")
async def list_mcp_servers(agent: AgentRuntime = Depends(get_agent)):
    """列出所有 MCP 服务器及状态。"""
    manager = agent.mcp_manager
    if not manager:
        return {"servers": []}

    servers = manager.list_servers()
    result = []
    for srv in servers:
        status = manager.get_server_status(srv["server_id"])
        result.append({
            **srv,
            "status": status.get("status", "disconnected") if status else "disconnected",
            "server_info": status.get("server_info", {}) if status else {},
            "capabilities": status.get("capabilities", {}) if status else {},
            "tools_count": status.get("tools_count", 0) if status else 0,
            "error": status.get("error") if status else None,
        })
    return {"servers": result}


@router.post("/servers")
async def add_mcp_server(
    body: MCPServerCreateRequest,
    agent: AgentRuntime = Depends(get_agent),
):
    """添加 MCP 服务器。"""
    manager = agent.mcp_manager
    if not manager:
        raise HTTPException(status_code=501, detail="MCP 管理器未初始化")

    # 校验传输方式参数完整性
    if body.transport == "stdio" and not body.command:
        raise HTTPException(status_code=400, detail="stdio 传输方式必须提供 command 字段")
    if body.transport in ("http_sse", "websocket") and not body.url:
        raise HTTPException(status_code=400, detail=f"{body.transport} 传输方式必须提供 url 字段")
    if body.transport not in ("stdio", "http_sse", "websocket"):
        raise HTTPException(status_code=400, detail=f"不支持的传输方式: {body.transport}，可选: stdio / http_sse / websocket")

    config = body.model_dump()
    server_id = manager.add_server(config)
    manager.save_config()

    if body.enabled:
        result = await manager.connect_server(server_id)
        return {"server_id": server_id, **result}

    return {"server_id": server_id, "status": "disconnected", "tools": [], "error": None}


@router.put("/servers/{server_id}")
async def update_mcp_server(
    server_id: str,
    body: MCPServerUpdateRequest,
    agent: AgentRuntime = Depends(get_agent),
):
    """更新 MCP 服务器配置。"""
    manager = agent.mcp_manager
    if not manager:
        raise HTTPException(status_code=501, detail="MCP 管理器未初始化")

    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    updated = manager.update_server(server_id, updates)
    if not updated:
        raise HTTPException(status_code=404, detail=f"MCP 服务器不存在: {server_id}")

    manager.save_config()
    server = manager.get_server(server_id)
    return server


@router.delete("/servers/{server_id}")
async def delete_mcp_server(
    server_id: str,
    agent: AgentRuntime = Depends(get_agent),
):
    """删除 MCP 服务器。"""
    manager = agent.mcp_manager
    if not manager:
        raise HTTPException(status_code=501, detail="MCP 管理器未初始化")

    status = manager.get_server_status(server_id)
    if status and status.get("status") == "connected":
        await manager.disconnect_server(server_id)

    removed = manager.remove_server(server_id)
    if not removed:
        raise HTTPException(status_code=404, detail=f"MCP 服务器不存在: {server_id}")

    manager.save_config()
    return {"status": "deleted", "server_id": server_id}


@router.post("/servers/{server_id}/connect")
async def connect_mcp_server(
    server_id: str,
    agent: AgentRuntime = Depends(get_agent),
):
    """连接 MCP 服务器。"""
    manager = agent.mcp_manager
    if not manager:
        raise HTTPException(status_code=501, detail="MCP 管理器未初始化")

    server = manager.get_server(server_id)
    if not server:
        raise HTTPException(status_code=404, detail=f"MCP 服务器不存在: {server_id}")

    result = await manager.connect_server(server_id)
    if result.get("status") == "error":
        raise HTTPException(status_code=502, detail=result.get("error", "连接失败"))

    return result


@router.post("/servers/{server_id}/disconnect")
async def disconnect_mcp_server(
    server_id: str,
    agent: AgentRuntime = Depends(get_agent),
):
    """断开 MCP 服务器。"""
    manager = agent.mcp_manager
    if not manager:
        raise HTTPException(status_code=501, detail="MCP 管理器未初始化")

    result = await manager.disconnect_server(server_id)
    return result


@router.get("/servers/{server_id}/tools")
async def get_mcp_server_tools(
    server_id: str,
    agent: AgentRuntime = Depends(get_agent),
):
    """获取服务器工具列表。"""
    manager = agent.mcp_manager
    if not manager:
        raise HTTPException(status_code=501, detail="MCP 管理器未初始化")

    server = manager.get_server(server_id)
    if not server:
        raise HTTPException(status_code=404, detail=f"MCP 服务器不存在: {server_id}")

    tools = await manager.get_server_tools(server_id)
    return {"server_id": server_id, "tools": tools}


@router.put("/servers/{server_id}/tools/{tool_name}/toggle")
async def toggle_mcp_tool(
    server_id: str,
    tool_name: str,
    body: MCPToolToggleRequest,
    agent: AgentRuntime = Depends(get_agent),
):
    """启停远程工具。"""
    manager = agent.mcp_manager
    if not manager:
        raise HTTPException(status_code=501, detail="MCP 管理器未初始化")

    result = await manager.toggle_tool(server_id, tool_name, body.enabled)
    return result
