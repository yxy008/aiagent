"""MCP 服务器管理器 -- 统一管理多个 MCP 客户端连接。

负责：
- 管理多个 MCP 服务器配置（增删改查）
- 配置持久化到 JSON 文件
- 动态连接/断开 MCP 服务器
- 远程工具注册/注销
- 工具启停
"""

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any

import structlog

from src.mcp.client.client import MCPClient
from src.mcp.client.transports.stdio import StdioClientTransport
from src.mcp.client.transports.http_sse import HttpSseClientTransport
from src.mcp.client.transports.websocket import WebSocketClientTransport
from src.mcp.integration.tool_bridge import register_mcp_tools

logger = structlog.get_logger(__name__)

_DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
    "config",
    "mcp_servers.json",
)


class MCPServerManager:
    """MCP 服务器管理器。

    管理多个 MCP 客户端连接，支持配置持久化、动态连接/断开、工具启停。
    """

    def __init__(self, config_path: str = _DEFAULT_CONFIG_PATH, tool_registry: Any = None):
        """初始化 MCP 服务器管理器。

        参数:
            config_path: 配置文件路径
            tool_registry: 本地工具注册表
        """
        self._config_path = config_path
        self._tool_registry = tool_registry
        self._servers: dict[str, dict[str, Any]] = {}
        self._clients: dict[str, MCPClient] = {}
        self._registered_tools: dict[str, list[str]] = {}
        self._disabled_tools: set[str] = set()

    def add_server(self, config: dict[str, Any]) -> str:
        """添加 MCP 服务器配置。

        如果同名 namespace 已存在，覆盖旧配置。

        参数:
            config: 服务器配置字典

        返回:
            服务器 ID
        """
        namespace = config.get("namespace", "")
        existing_id = None
        for sid, srv in self._servers.items():
            if srv.get("namespace") == namespace:
                existing_id = sid
                break

        if existing_id:
            self._servers.pop(existing_id, None)
            server_id = existing_id
        else:
            server_id = f"srv_{uuid.uuid4().hex[:8]}"

        server_config = {
            "server_id": server_id,
            "name": config.get("name", ""),
            "transport": config.get("transport", "stdio"),
            "command": config.get("command", ""),
            "args": config.get("args", []),
            "env": config.get("env", {}),
            "url": config.get("url", ""),
            "namespace": namespace,
            "enabled": config.get("enabled", True),
            "auto_reconnect": config.get("auto_reconnect", True),
            "max_reconnect_attempts": config.get("max_reconnect_attempts", 5),
            "description": config.get("description", ""),
        }
        self._servers[server_id] = server_config
        return server_id

    def remove_server(self, server_id: str) -> bool:
        """删除 MCP 服务器配置。

        参数:
            server_id: 服务器 ID

        返回:
            True 表示删除成功，False 表示服务器不存在
        """
        if server_id not in self._servers:
            return False
        self._servers.pop(server_id)
        self._clients.pop(server_id, None)
        self._registered_tools.pop(server_id, None)
        return True

    def update_server(self, server_id: str, updates: dict[str, Any]) -> bool:
        """更新 MCP 服务器配置。

        参数:
            server_id: 服务器 ID
            updates: 需要更新的字段字典

        返回:
            True 表示更新成功，False 表示服务器不存在
        """
        if server_id not in self._servers:
            return False
        for key, value in updates.items():
            if key != "server_id":
                self._servers[server_id][key] = value
        return True

    def get_server(self, server_id: str) -> dict[str, Any] | None:
        """获取单个 MCP 服务器配置。

        参数:
            server_id: 服务器 ID

        返回:
            服务器配置字典，不存在返回 None
        """
        return self._servers.get(server_id)

    def list_servers(self) -> list[dict[str, Any]]:
        """列出所有 MCP 服务器配置。

        返回:
            服务器配置字典列表
        """
        return list(self._servers.values())

    def get_server_status(self, server_id: str) -> dict[str, Any] | None:
        """获取服务器运行状态。

        参数:
            server_id: 服务器 ID

        返回:
            状态字典，包含 status/server_info/capabilities/tools_count/error
        """
        server = self._servers.get(server_id)
        if server is None:
            return None

        client = self._clients.get(server_id)
        if client and client.is_connected:
            server_info = {}
            capabilities = {}
            if client.server_info:
                server_info = client.server_info.to_dict() if hasattr(client.server_info, "to_dict") else {}
            if client.server_capabilities:
                capabilities = client.server_capabilities.to_dict() if hasattr(client.server_capabilities, "to_dict") else {}
            return {
                "server_id": server_id,
                "status": "connected",
                "server_info": server_info,
                "capabilities": capabilities,
                "tools_count": len(self._registered_tools.get(server_id, [])),
                "error": None,
            }

        return {
            "server_id": server_id,
            "status": "disconnected",
            "server_info": {},
            "capabilities": {},
            "tools_count": 0,
            "error": None,
        }

    async def connect_server(self, server_id: str) -> dict[str, Any]:
        """连接 MCP 服务器。

        参数:
            server_id: 服务器 ID

        返回:
            连接结果字典，包含 status/tools/error
        """
        server = self._servers.get(server_id)
        if server is None:
            return {"server_id": server_id, "status": "error", "tools": [], "error": "服务器不存在"}

        try:
            transport = self._create_transport(server)
            client = MCPClient(transport)
            await client.connect()

            self._clients[server_id] = client

            registered = []
            if self._tool_registry:
                registered = await register_mcp_tools(
                    client,
                    self._tool_registry,
                    namespace=server.get("namespace", ""),
                )
            self._registered_tools[server_id] = registered

            server_info = {}
            capabilities = {}
            if client.server_info:
                server_info = client.server_info.to_dict() if hasattr(client.server_info, "to_dict") else {}
            if client.server_capabilities:
                capabilities = client.server_capabilities.to_dict() if hasattr(client.server_capabilities, "to_dict") else {}

            logger.info(
                "mcp_manager.server_connected",
                server_id=server_id,
                name=server.get("name"),
                tools=registered,
            )

            return {
                "server_id": server_id,
                "status": "connected",
                "server_info": server_info,
                "capabilities": capabilities,
                "tools": registered,
                "error": None,
            }
        except Exception as e:
            error_msg = str(e) or repr(e) or type(e).__name__
            logger.error(
                "mcp_manager.connect_failed",
                server_id=server_id,
                error=error_msg,
                exc_info=True,
            )
            return {
                "server_id": server_id,
                "status": "error",
                "tools": [],
                "error": error_msg,
            }

    async def disconnect_server(self, server_id: str) -> dict[str, Any]:
        """断开 MCP 服务器。

        参数:
            server_id: 服务器 ID

        返回:
            断开结果字典
        """
        client = self._clients.get(server_id)
        tools_removed = list(self._registered_tools.get(server_id, []))

        if client:
            try:
                await client.disconnect()
            except Exception:
                pass

        await self._unregister_tools(server_id)

        self._clients.pop(server_id, None)
        self._registered_tools.pop(server_id, None)

        logger.info(
            "mcp_manager.server_disconnected",
            server_id=server_id,
            tools_removed=tools_removed,
        )

        return {
            "server_id": server_id,
            "status": "disconnected",
            "tools_removed": tools_removed,
        }

    async def get_server_tools(self, server_id: str) -> list[dict[str, Any]]:
        """获取服务器远程工具列表。

        参数:
            server_id: 服务器 ID

        返回:
            工具信息字典列表
        """
        client = self._clients.get(server_id)
        if not client or not client.is_connected:
            return []

        remote_tools = await client.list_tools()
        registered = self._registered_tools.get(server_id, [])
        namespace = self._servers.get(server_id, {}).get("namespace", "")

        tools = []
        for rt in remote_tools:
            tool_name = f"{namespace}_{rt.name}" if namespace else f"mcp_{rt.name}"
            tools.append({
                "tool_name": tool_name,
                "remote_name": rt.name,
                "description": rt.description,
                "enabled": tool_name not in self._disabled_tools,
                "input_schema": rt.input_schema,
                "registered": tool_name in registered,
            })
        return tools

    async def toggle_tool(self, server_id: str, tool_name: str, enabled: bool) -> dict[str, Any]:
        """启停远程工具。

        参数:
            server_id: 服务器 ID
            tool_name: 注册后的工具名
            enabled: 是否启用

        返回:
            操作结果字典
        """
        if enabled:
            self._disabled_tools.discard(tool_name)
        else:
            self._disabled_tools.add(tool_name)
            if self._tool_registry:
                self._tool_registry.unregister(tool_name)

        return {
            "tool_name": tool_name,
            "enabled": enabled,
        }

    async def _unregister_tools(self, server_id: str) -> None:
        """注销服务器注册的所有工具。

        参数:
            server_id: 服务器 ID
        """
        tools = self._registered_tools.get(server_id, [])
        if self._tool_registry:
            for tool_name in tools:
                try:
                    self._tool_registry.unregister(tool_name)
                except Exception:
                    pass

    def _create_transport(self, server: dict[str, Any]) -> StdioClientTransport | HttpSseClientTransport | WebSocketClientTransport:
        """根据服务器配置创建传输层。

        支持三种传输方式：
        - stdio: 本地子进程模式，通过 stdin/stdout 通信
        - http_sse: 网络模式，通过 HTTP POST + SSE 通信
        - websocket: 全双工模式，通过 WebSocket 通信

        参数:
            server: 服务器配置字典

        返回:
            传输层实例

        异常:
            ValueError: 不支持的传输方式
        """
        transport_type = server.get("transport", "stdio")
        if transport_type == "stdio":
            return StdioClientTransport(
                command=server.get("command", "python"),
                args=server.get("args", []),
                env=server.get("env"),
            )
        elif transport_type == "http_sse":
            url = server.get("url", "")
            if not url:
                raise ValueError("http_sse 传输方式必须提供 url 字段")
            return HttpSseClientTransport(base_url=url)
        elif transport_type == "websocket":
            url = server.get("url", "")
            if not url:
                raise ValueError("websocket 传输方式必须提供 url 字段")
            return WebSocketClientTransport(url=url)
        raise ValueError(f"暂不支持的传输方式: {transport_type}")

    def save_config(self) -> None:
        """将当前配置持久化到 JSON 文件。"""
        config_data = {
            "servers": list(self._servers.values()),
        }
        os.makedirs(os.path.dirname(self._config_path), exist_ok=True)
        with open(self._config_path, "w", encoding="utf-8") as f:
            json.dump(config_data, f, ensure_ascii=False, indent=2)
        logger.info("mcp_manager.config_saved", path=self._config_path)

    def load_config(self) -> None:
        """从 JSON 文件加载配置。"""
        if not os.path.exists(self._config_path):
            return
        try:
            with open(self._config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for server_data in data.get("servers", []):
                server_id = server_data.get("server_id", f"srv_{uuid.uuid4().hex[:8]}")
                server_data["server_id"] = server_id
                self._servers[server_id] = server_data
            logger.info("mcp_manager.config_loaded", count=len(self._servers))
        except Exception as e:
            logger.warning("mcp_manager.config_load_failed", error=str(e))

    async def connect_all_enabled(self) -> None:
        """连接所有 enabled=True 的服务器。"""
        for server_id, server in self._servers.items():
            if server.get("enabled", True):
                result = await self.connect_server(server_id)
                if result["status"] == "error":
                    logger.warning(
                        "mcp_manager.auto_connect_failed",
                        server_id=server_id,
                        error=result.get("error"),
                    )

    async def disconnect_all(self) -> None:
        """断开所有服务器连接。"""
        for server_id in list(self._clients.keys()):
            await self.disconnect_server(server_id)
