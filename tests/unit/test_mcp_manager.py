"""MCP 服务器管理器测试用例。

TDD Red 阶段：先编写所有测试用例，实现 MCPServerManager 后全部通过。

测试覆盖：
1. 添加/删除/列出 MCP 服务器配置
2. 配置持久化（保存/加载）
3. 连接/断开 MCP 服务器
4. 远程工具注册/注销
5. 工具启停
6. API 端点
"""

import asyncio
import json
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))


# ========== MCPServerManager 单元测试 ==========


@pytest.mark.asyncio
async def test_mcp_manager_add_server():
    """测试添加 MCP 服务器配置。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    config = {
        "name": "测试服务器",
        "transport": "stdio",
        "command": "python",
        "args": ["test_server.py"],
        "namespace": "test",
        "enabled": True,
        "description": "测试用 MCP 服务器",
    }
    server_id = manager.add_server(config)
    assert server_id is not None
    assert len(server_id) > 0

    servers = manager.list_servers()
    assert len(servers) == 1
    assert servers[0]["name"] == "测试服务器"
    assert servers[0]["namespace"] == "test"


@pytest.mark.asyncio
async def test_mcp_manager_add_server_duplicate_namespace():
    """测试添加相同命名空间的服务器时自动覆盖。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    config1 = {
        "name": "服务器V1",
        "transport": "stdio",
        "command": "python",
        "args": ["v1.py"],
        "namespace": "rag",
        "enabled": True,
        "description": "V1",
    }
    config2 = {
        "name": "服务器V2",
        "transport": "stdio",
        "command": "python",
        "args": ["v2.py"],
        "namespace": "rag",
        "enabled": True,
        "description": "V2",
    }
    manager.add_server(config1)
    manager.add_server(config2)

    servers = manager.list_servers()
    rag_servers = [s for s in servers if s["namespace"] == "rag"]
    assert len(rag_servers) == 1
    assert rag_servers[0]["name"] == "服务器V2"


@pytest.mark.asyncio
async def test_mcp_manager_remove_server():
    """测试删除 MCP 服务器配置。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    config = {
        "name": "待删除服务器",
        "transport": "stdio",
        "command": "python",
        "args": ["del.py"],
        "namespace": "del",
        "enabled": True,
        "description": "将被删除",
    }
    server_id = manager.add_server(config)
    assert len(manager.list_servers()) == 1

    removed = manager.remove_server(server_id)
    assert removed is True
    assert len(manager.list_servers()) == 0


@pytest.mark.asyncio
async def test_mcp_manager_remove_server_not_found():
    """测试删除不存在的服务器返回 False。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    removed = manager.remove_server("nonexistent_id")
    assert removed is False


@pytest.mark.asyncio
async def test_mcp_manager_list_servers():
    """测试列出所有 MCP 服务器。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    for i in range(3):
        manager.add_server({
            "name": f"服务器{i}",
            "transport": "stdio",
            "command": "python",
            "args": [f"s{i}.py"],
            "namespace": f"ns{i}",
            "enabled": True,
            "description": f"描述{i}",
        })

    servers = manager.list_servers()
    assert len(servers) == 3
    names = {s["name"] for s in servers}
    assert names == {"服务器0", "服务器1", "服务器2"}


@pytest.mark.asyncio
async def test_mcp_manager_get_server():
    """测试获取单个 MCP 服务器配置。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    config = {
        "name": "目标服务器",
        "transport": "stdio",
        "command": "python",
        "args": ["target.py"],
        "namespace": "target",
        "enabled": True,
        "description": "目标",
    }
    server_id = manager.add_server(config)

    server = manager.get_server(server_id)
    assert server is not None
    assert server["name"] == "目标服务器"
    assert server["namespace"] == "target"


@pytest.mark.asyncio
async def test_mcp_manager_get_server_not_found():
    """测试获取不存在的服务器返回 None。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    server = manager.get_server("nonexistent_id")
    assert server is None


@pytest.mark.asyncio
async def test_mcp_manager_persist_config(tmp_path):
    """测试配置持久化到 JSON 文件。"""
    from src.mcp.integration.server_manager import MCPServerManager

    config_path = str(tmp_path / "mcp_servers.json")
    manager = MCPServerManager(config_path=config_path)

    manager.add_server({
        "name": "持久化测试",
        "transport": "stdio",
        "command": "python",
        "args": ["persist.py"],
        "namespace": "persist",
        "enabled": True,
        "description": "持久化测试",
    })
    manager.save_config()

    assert os.path.exists(config_path)
    with open(config_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data["servers"]) == 1
    assert data["servers"][0]["name"] == "持久化测试"


@pytest.mark.asyncio
async def test_mcp_manager_load_config(tmp_path):
    """测试从 JSON 文件加载配置。"""
    from src.mcp.integration.server_manager import MCPServerManager

    config_path = str(tmp_path / "mcp_servers.json")
    config_data = {
        "servers": [
            {
                "server_id": "srv_loaded",
                "name": "已加载服务器",
                "transport": "stdio",
                "command": "python",
                "args": ["loaded.py"],
                "namespace": "loaded",
                "enabled": True,
                "auto_reconnect": True,
                "max_reconnect_attempts": 5,
                "description": "从文件加载",
                "env": {},
                "url": "",
            }
        ]
    }
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config_data, f, ensure_ascii=False)

    manager = MCPServerManager(config_path=config_path)
    manager.load_config()

    servers = manager.list_servers()
    assert len(servers) == 1
    assert servers[0]["name"] == "已加载服务器"


@pytest.mark.asyncio
async def test_mcp_manager_connect_stdio():
    """测试连接 stdio MCP 服务器（mock）。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    server_id = manager.add_server({
        "name": "Mock服务器",
        "transport": "stdio",
        "command": "python",
        "args": ["mock.py"],
        "namespace": "mock",
        "enabled": True,
        "description": "Mock测试",
    })

    mock_client = AsyncMock()
    mock_client.is_connected = True
    mock_client.server_info = MagicMock()
    mock_client.server_info.to_dict = MagicMock(return_value={"name": "mock-server", "version": "1.0.0"})
    mock_client.server_capabilities = MagicMock()
    mock_client.server_capabilities.to_dict = MagicMock(return_value={"tools": True})
    mock_client.list_tools = AsyncMock(return_value=[])

    with patch("src.mcp.integration.server_manager.MCPClient", return_value=mock_client):
        with patch("src.mcp.integration.server_manager.StdioClientTransport"):
            with patch("src.mcp.integration.server_manager.register_mcp_tools", new_callable=AsyncMock, return_value=[]):
                result = await manager.connect_server(server_id)

    assert result["status"] == "connected"
    assert result["server_id"] == server_id


@pytest.mark.asyncio
async def test_mcp_manager_disconnect():
    """测试断开 MCP 服务器。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    server_id = manager.add_server({
        "name": "断开测试",
        "transport": "stdio",
        "command": "python",
        "args": ["disc.py"],
        "namespace": "disc",
        "enabled": True,
        "description": "断开测试",
    })

    mock_client = AsyncMock()
    mock_client.is_connected = True
    mock_client.disconnect = AsyncMock()
    manager._clients[server_id] = mock_client
    manager._registered_tools[server_id] = ["disc_tool1", "disc_tool2"]

    with patch.object(manager, "_unregister_tools", new_callable=AsyncMock) as mock_unregister:
        result = await manager.disconnect_server(server_id)

    assert result["status"] == "disconnected"
    mock_client.disconnect.assert_called_once()


@pytest.mark.asyncio
async def test_mcp_manager_get_server_status():
    """测试获取服务器运行状态。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    server_id = manager.add_server({
        "name": "状态测试",
        "transport": "stdio",
        "command": "python",
        "args": ["status.py"],
        "namespace": "status",
        "enabled": True,
        "description": "状态测试",
    })

    status = manager.get_server_status(server_id)
    assert status is not None
    assert status["status"] == "disconnected"

    mock_client = AsyncMock()
    mock_client.is_connected = True
    mock_client.server_info = MagicMock()
    mock_client.server_info.to_dict = MagicMock(return_value={"name": "test", "version": "1.0"})
    mock_client.server_capabilities = MagicMock()
    mock_client.server_capabilities.to_dict = MagicMock(return_value={"tools": True})
    mock_client.list_tools = AsyncMock(return_value=[])
    manager._clients[server_id] = mock_client

    status = manager.get_server_status(server_id)
    assert status["status"] == "connected"


@pytest.mark.asyncio
async def test_mcp_manager_get_server_tools():
    """测试获取服务器远程工具列表。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    server_id = manager.add_server({
        "name": "工具测试",
        "transport": "stdio",
        "command": "python",
        "args": ["tools.py"],
        "namespace": "tools",
        "enabled": True,
        "description": "工具测试",
    })

    from src.mcp.types import MCPTool
    mock_tool = MCPTool(
        name="search",
        description="搜索知识库",
        input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
    )

    mock_client = AsyncMock()
    mock_client.is_connected = True
    mock_client.list_tools = AsyncMock(return_value=[mock_tool])
    manager._clients[server_id] = mock_client
    manager._registered_tools[server_id] = ["tools_search"]

    tools = await manager.get_server_tools(server_id)
    assert len(tools) == 1
    assert tools[0]["remote_name"] == "search"
    assert tools[0]["tool_name"] == "tools_search"


@pytest.mark.asyncio
async def test_mcp_manager_toggle_tool():
    """测试启停远程工具。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    server_id = manager.add_server({
        "name": "启停测试",
        "transport": "stdio",
        "command": "python",
        "args": ["toggle.py"],
        "namespace": "toggle",
        "enabled": True,
        "description": "启停测试",
    })
    manager._registered_tools[server_id] = ["toggle_search"]

    mock_registry = MagicMock()
    mock_registry.unregister = MagicMock(return_value=True)
    manager._tool_registry = mock_registry

    result = await manager.toggle_tool(server_id, "toggle_search", enabled=False)
    assert result["enabled"] is False


@pytest.mark.asyncio
async def test_mcp_manager_connect_failed():
    """测试连接失败时状态为 error。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    server_id = manager.add_server({
        "name": "失败测试",
        "transport": "stdio",
        "command": "python",
        "args": ["fail.py"],
        "namespace": "fail",
        "enabled": True,
        "description": "连接失败测试",
    })

    with patch("src.mcp.integration.server_manager.MCPClient") as MockClient:
        mock_client = MockClient.return_value
        mock_client.connect = AsyncMock(side_effect=ConnectionRefusedError("Connection refused"))
        result = await manager.connect_server(server_id)

    assert result["status"] == "error"
    assert "Connection refused" in result["error"]


@pytest.mark.asyncio
async def test_mcp_manager_update_server():
    """测试更新 MCP 服务器配置。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    server_id = manager.add_server({
        "name": "原始名称",
        "transport": "stdio",
        "command": "python",
        "args": ["original.py"],
        "namespace": "update",
        "enabled": True,
        "description": "原始描述",
    })

    updated = manager.update_server(server_id, {
        "name": "更新名称",
        "description": "更新描述",
    })
    assert updated is True

    server = manager.get_server(server_id)
    assert server["name"] == "更新名称"
    assert server["description"] == "更新描述"


@pytest.mark.asyncio
async def test_mcp_manager_update_server_not_found():
    """测试更新不存在的服务器返回 False。"""
    from src.mcp.integration.server_manager import MCPServerManager

    manager = MCPServerManager()
    updated = manager.update_server("nonexistent_id", {"name": "新名称"})
    assert updated is False
