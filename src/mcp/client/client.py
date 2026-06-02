"""MCP Client 核心 — 连接生命周期管理、握手协商、工具发现与调用。

本文件是 MCP 客户端的核心类，负责与 MCP 服务器建立连接并进行完整生命周期管理。

管理的功能：
  1. 传输层连接（Transport connection）
  2. 初始化握手（Initialize handshake + capability negotiation）
  3. 工具发现（tools/list）
  4. 工具调用（tools/call）
  5. 资源发现与读取（resources/list, resources/read）
  6. 提示模板获取（prompts/list, prompts/get）
  7. 健康检查（ping）
  8. 优雅关闭（disconnect）
  9. 自动重连（reconnect with exponential backoff）

连接生命周期：
  1. 创建 MCPClient(transport) → 准备连接
  2. await client.connect() → 建立传输 + 握手
  3. await client.list_tools() → 发现远程工具
  4. await client.call_tool(...) → 调用远程工具
  5. await client.disconnect() → 断开连接

用法示例：
    client = MCPClient(transport)
    await client.connect()
    tools = await client.list_tools()
    result = await client.call_tool("lookup_customer", {"customer_id": "C001"})
    await client.disconnect()

重连机制：
  支持指数退避重连，最多尝试 max_attempts 次，
  每次退避时间为 backoff * 2^attempt 秒。
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from src.mcp.client.transports.base import ClientTransport
from src.mcp.protocol.jsonrpc import JSONRPCNotification, JSONRPCRequest, JSONRPCResponse
from src.mcp.protocol.errors import JSONRPCError, MCPErrorCode
from src.mcp.protocol.lifecycle import (
    InitializeRequest,
    InitializeResult,
    MCP_PROTOCOL_VERSION,
    validate_protocol_version,
)
from src.mcp.types import Capabilities, Implementation, MCPTool, ToolResult

logger = structlog.get_logger(__name__)


class MCPClient:
    """连接到 MCP 服务器，发现并调用远程工具。

    提供了从连接到调用到断开的完整客户端生命周期管理。
    支持三种传输方式：stdio（子进程）、HTTP+SSE、WebSocket。
    """

    def __init__(
        self,
        transport: ClientTransport,  # 客户端传输层实现
        client_info: Implementation | None = None,  # 客户端元数据
        client_capabilities: Capabilities | None = None,  # 客户端能力声明
    ):
        """初始化 MCP 客户端。

        Args:
            transport: 传输层实现（stdio/http_sse/websocket）
            client_info: 客户端实现元数据，默认 "aiagent-client"
            client_capabilities: 客户端能力声明，默认空能力
        """
        self.transport = transport
        self.client_info = client_info or Implementation("aiagent-client", "1.0.0")
        self.client_capabilities = client_capabilities or Capabilities()

        # 服务器信息（握手后获取）
        self._server_info: Implementation | None = None
        self._server_capabilities: Capabilities | None = None
        self._initialized = False  # 握手完成标志
        self._request_id = 0  # 单调递增的请求 ID 计数器

        # 重连配置
        self._reconnect_enabled = False
        self._max_reconnect_attempts = 5  # 最大重连次数
        self._reconnect_backoff = 2  # 基础退避时间（秒）

    # ── 连接生命周期 ────────────────────────────

    async def connect(self) -> None:
        """连接到 MCP 服务器并完成初始化握手。

        连接流程：
          1. 建立传输层连接
          2. 发送 initialize 请求（携客户端能力和元数据）
          3. 接收服务器响应（含服务器能力和元数据）
          4. 发送 initialized 通知（确认就绪）
        """
        logger.info("mcp.client.connecting")

        # 第一步：建立传输层连接
        await self.transport.connect()

        # 第二步：发送 initialize 握手请求
        init_result = await self._initialize()

        # 第三步：发送 initialized 通知
        await self._send_initialized()

        self._initialized = True  # 标记握手完成
        logger.info(
            "mcp.client.connected",
            server_name=self._server_info.name if self._server_info else "unknown",
            server_version=self._server_info.version if self._server_info else "unknown",
        )

    async def _initialize(self) -> InitializeResult:
        """执行初始化握手：发送 initialize 请求并解析服务器响应。

        过程：
          1. 构造 InitializeRequest（协议版本+客户端能力+客户端信息）
          2. 通过传输层发送 initialize JSON-RPC 请求
          3. 解析服务器返回的 InitializeResult
          4. 记录服务器的能力和元数据

        Returns:
            服务器的 InitializeResult

        Raises:
            JSONRPCError(HANDSHAKE_FAILED): 握手失败（服务器返回错误）
        """
        params = InitializeRequest(
            protocol_version=MCP_PROTOCOL_VERSION,  # 使用支持的协议版本
            capabilities=self.client_capabilities,  # 声明客户端能力
            client_info=self.client_info,  # 客户端元数据
        )

        # 发送 JSON-RPC "initialize" 请求
        response = await self._send_request("initialize", params.to_dict())

        if response.is_error():  # 服务器返回了错误响应
            err = response.error
            raise JSONRPCError(
                MCPErrorCode.HANDSHAKE_FAILED,
                f"Initialize failed: {err.message if err else 'unknown'}",
                response.error.to_dict() if response.error else None,
            )

        # 解析服务器响应，记录服务器能力和元数据
        result = InitializeResult.from_dict(response.result)
        self._server_info = result.server_info
        self._server_capabilities = result.capabilities

        return result

    async def _send_initialized(self) -> None:
        """发送 'initialized' 通知以确认客户端已就绪。

        这是 MCP 握手的最后一步：客户端发送通知告知服务器它已准备好。
        """
        notification = JSONRPCNotification(method="notifications/initialized")
        await self.transport.send_notification(notification)

    async def disconnect(self) -> None:
        """优雅地断开与服务器的连接。

        清理初始化状态并关闭传输层连接。
        """
        self._initialized = False
        await self.transport.disconnect()
        logger.info("mcp.client.disconnected")

    # ── 健康检查 ────────────────────────────────────

    async def ping(self) -> bool:
        """发送 ping 检测服务器是否存活。

        如果 ping 失败（异常或错误响应），返回 False。

        Returns:
            True 表示服务器正常响应，False 表示服务器无响应
        """
        try:
            response = await self._send_request("ping", {})
            return not response.is_error()  # 非错误响应即表示正常
        except Exception:  # 传输层异常（连接断开等）
            return False

    # ── 工具发现 ──────────────────────────────────

    async def list_tools(self) -> list[MCPTool]:
        """发现服务器上所有可用的工具。

        发送 tools/list 请求，解析返回的工具列表为 MCPTool 对象列表。

        Returns:
            MCPTool 列表；如果请求失败则返回空列表
        """
        response = await self._send_request("tools/list", {})
        if response.is_error():  # 服务器返回错误（可能未初始化或不支持 tools 能力）
            logger.error("mcp.client.list_tools_failed", error=response.error.to_dict() if response.error else None)
            return []

        tools_data = response.result.get("tools", [])
        return [MCPTool.from_dict(t) for t in tools_data]  # 反序列化为 MCPTool 对象

    async def get_tool(self, name: str) -> MCPTool | None:
        """按名称获取特定的工具定义。

        先调用 list_tools() 获取全部工具，再按名称过滤。

        Args:
            name: 工具名称

        Returns:
            MCPTool 或 None（如果工具不存在）
        """
        tools = await self.list_tools()
        for tool in tools:
            if tool.name == name:
                return tool
        return None

    # ── 工具调用 ─────────────────────────────────

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """调用服务器上的工具并返回执行结果。

        发送 tools/call 请求，携带工具名称和参数字典。

        Args:
            name: 工具名称
            arguments: 工具参数字典

        Returns:
            ToolResult 对象（含 content 和 isError）
        """
        response = await self._send_request("tools/call", {
            "name": name,
            "arguments": arguments,
        })

        if response.is_error():  # 服务器返回错误（工具不存在/执行失败等）
            err = response.error
            return ToolResult.error(
                f"MCP error [{err.code if err else -1}]: {err.message if err else 'unknown'}"
            )

        return ToolResult.from_dict(response.result)

    # ── 资源操作 ───────────────────────────────────────

    async def list_resources(self) -> list[dict[str, Any]]:
        """列出服务器上的可用资源。

        只有服务器声明了 resources 能力时才发送请求。

        Returns:
            资源定义列表；如果服务器不支持或请求失败则返回空列表
        """
        # 先检查服务器是否支持 resources 能力
        if not self._server_capabilities or not self._server_capabilities.resources:
            return []
        response = await self._send_request("resources/list", {})
        if response.is_error():
            return []
        return response.result.get("resources", [])

    async def read_resource(self, uri: str) -> dict[str, Any] | None:
        """读取指定 URI 的资源内容。

        只有服务器声明了 resources 能力时才发送请求。

        Args:
            uri: 资源 URI

        Returns:
            资源内容字典；如果服务器不支持或资源不存在则返回 None
        """
        if not self._server_capabilities or not self._server_capabilities.resources:
            return None
        response = await self._send_request("resources/read", {"uri": uri})
        if response.is_error():
            return None
        return response.result

    # ── 提示模板操作 ─────────────────────────────────────────

    async def list_prompts(self) -> list[dict[str, Any]]:
        """列出服务器上的可用提示模板。

        只有服务器声明了 prompts 能力时才发送请求。

        Returns:
            提示模板定义列表；如果服务器不支持或请求失败则返回空列表
        """
        if not self._server_capabilities or not self._server_capabilities.prompts:
            return []
        response = await self._send_request("prompts/list", {})
        if response.is_error():
            return []
        return response.result.get("prompts", [])

    async def get_prompt(self, name: str, arguments: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """获取指定提示模板的内容。

        Args:
            name: 模板名称
            arguments: 可选的模板参数

        Returns:
            消息列表；如果服务器不支持或请求失败则返回空列表
        """
        response = await self._send_request("prompts/get", {
            "name": name,
            "arguments": arguments or {},
        })
        if response.is_error():
            return []
        return response.result.get("messages", [])

    # ── 重连机制 ────────────────────────────────────

    def enable_reconnect(self, max_attempts: int = 5, backoff_seconds: int = 2) -> None:
        """启用自动重连功能并配置参数。

        Args:
            max_attempts: 最大重连尝试次数
            backoff_seconds: 基础退避时间（秒），实际延迟 = backoff * 2^attempt
        """
        self._reconnect_enabled = True
        self._max_reconnect_attempts = max_attempts
        self._reconnect_backoff = backoff_seconds

    async def reconnect(self) -> bool:
        """尝试使用指数退避策略重新连接。

        每次重连失败后等待指数增长的退避时间。
        退避公式：delay = backoff * 2^attempt

        Returns:
            True 表示重连成功，False 表示所有尝试均失败
        """
        for attempt in range(self._max_reconnect_attempts):
            delay = self._reconnect_backoff * (2 ** attempt)  # 指数退避
            logger.info("mcp.client.reconnecting", attempt=attempt + 1, delay=delay)
            await asyncio.sleep(delay)
            try:
                await self.connect()  # 尝试重新连接
                logger.info("mcp.client.reconnected")
                return True
            except Exception as e:  # 连接失败，继续下一次尝试
                logger.warning("mcp.client.reconnect_failed", attempt=attempt + 1, error=str(e))

        # 所有重连尝试均失败
        logger.error("mcp.client.reconnect_exhausted", attempts=self._max_reconnect_attempts)
        return False

    # ── 内部方法 ────────────────────────────────────────

    async def _send_request(self, method: str, params: dict[str, Any]) -> JSONRPCResponse:
        """发送 JSON-RPC 请求并获取响应。

        构建 JSONRPCRequest 并通过传输层发送。

        Args:
            method: JSON-RPC 方法名（如 "tools/list"）
            params: 方法参数字典

        Returns:
            服务器的 JSONRPCResponse 对象
        """
        request = JSONRPCRequest(
            id=self._next_id(),  # 自动分配递增的请求 ID
            method=method,
            params=params,
        )
        return await self.transport.send_request(request)

    def _next_id(self) -> int:
        """生成下一个单调递增的请求 ID。

        每个请求需要唯一的 id，用于匹配请求和响应。

        Returns:
            递增后的请求 ID
        """
        self._request_id += 1
        return self._request_id

    # ── 属性 ──────────────────────────────────────

    @property
    def server_info(self) -> Implementation | None:
        """获取已连接服务器的实现元数据。

        Returns:
            服务器 Implementation，如果未连接则返回 None
        """
        return self._server_info

    @property
    def server_capabilities(self) -> Capabilities | None:
        """获取已连接服务器的能力声明。

        Returns:
            服务器 Capabilities，如果未连接则返回 None
        """
        return self._server_capabilities

    @property
    def is_connected(self) -> bool:
        """检查是否已连接到服务器。

        需要同时满足：握手完成 + 传输层连接正常。

        Returns:
            True 表示已连接并可用
        """
        return self._initialized and self.transport.is_connected()