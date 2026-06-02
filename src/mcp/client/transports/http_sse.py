"""HTTP+SSE 客户端传输层 — 通过 HTTP POST 和 Server-Sent Events 连接远程 MCP 服务器。

本文件实现了 MCP 客户端的 HTTP + SSE（Server-Sent Events）传输层。
适用于通过网络连接到远程 MCP 服务器的场景。

协议模式：
  POST /mcp → 发送 JSON-RPC 请求，响应在 HTTP response body 中返回
  GET  /sse → 接收服务器推送的 JSON-RPC 响应和通知（SSE 流）

与 stdio 传输层的区别：
  - stdio: 本地子进程，同步请求-响应
  - HTTP+SSE: 远程网络，支持异步推送

当前实现：
  - 使用 httpx 库进行 HTTP 通信
  - 请求/响应通过单个 POST 往返（同步模式）
  - SSE 流功能为参考实现（生产环境需完善）

架构要点：
  - 请求通过 HTTP POST 发送，响应从 HTTP response body 中解析
  - 传输层自动管理 HTTP 客户端的创建和销毁
  - 错误统一包装为 JSONRPCError(TRANSPORT_ERROR)
"""

from __future__ import annotations

import json
from typing import Any

import structlog

from src.mcp.protocol.jsonrpc import (
    JSONRPCNotification,
    JSONRPCRequest,
    JSONRPCResponse,
)
from src.mcp.protocol.errors import JSONRPCError
from src.mcp.client.transports.base import ClientTransport

logger = structlog.get_logger(__name__)


class HttpSseClientTransport(ClientTransport):
    """通过 HTTP POST + SSE 连接到 MCP 服务器。

    POST /mcp → 发送 JSON-RPC 请求
    GET  /sse → 接收 JSON-RPC 响应和通知（SSE 流）
    """

    def __init__(self, base_url: str = "http://localhost:9000"):
        """初始化 HTTP+SSE 客户端传输层。

        Args:
            base_url: 服务器的基础 URL，默认 "http://localhost:9000"
        """
        self.base_url = base_url.rstrip("/")  # 去除尾部斜杠，便于拼接路径
        self._connected = False  # 连接状态
        self._pending_requests: dict[int | str, asyncio.Future[JSONRPCResponse]] = {}  # 待处理请求
        self._request_id = 0  # 请求 ID 计数器

    async def connect(self) -> None:
        """建立 HTTP 连接（创建 httpx 异步客户端）。

        创建带有默认超时的 httpx.AsyncClient 实例。
        """
        import httpx  # 延迟导入，避免强依赖
        self._client = httpx.AsyncClient(timeout=30.0)  # HTTP 请求超时 30 秒
        self._connected = True
        logger.info("mcp.http_sse_client.connected", url=self.base_url)

    async def send_request(self, request: JSONRPCRequest) -> JSONRPCResponse:
        """发送 JSON-RPC 请求到服务器并获取响应。

        HTTP POST 到 /mcp 端点，请求体为 JSON-RPC 请求 JSON。

        Args:
            request: JSON-RPC 请求对象

        Returns:
            JSON-RPC 响应对象

        Raises:
            JSONRPCError(TRANSPORT_ERROR): 连接未建立或 HTTP 请求失败
        """
        if not self._connected:
            raise JSONRPCError(-32098, "Transport not connected")

        try:
            # POST 到 /mcp 端点
            resp = await self._client.post(
                f"{self.base_url}/mcp",
                json=request.to_dict(),
            )
            resp.raise_for_status()  # 检查 HTTP 状态码（非 2xx 抛出异常）
            data = resp.json()

            # 根据响应中是否有 error 字段来构建 Response
            return JSONRPCResponse(
                id=data.get("id"),
                result=data.get("result"),
                error=JSONRPCError.from_dict(data["error"]) if "error" in data else None,
            )
        except Exception as e:  # 网络错误或其他异常
            raise JSONRPCError(-32097, f"HTTP transport error: {e}")

    async def send_notification(self, notification: JSONRPCNotification) -> None:
        """发送单向通知到服务器。

        通知通过相同的 /mcp 端点 POST 发送，但不等待响应。

        Args:
            notification: JSON-RPC 通知对象
        """
        if not self._connected:
            return  # 静默忽略
        try:
            await self._client.post(
                f"{self.base_url}/mcp",
                json=notification.to_dict(),
            )
        except Exception:
            pass  # 通知发送失败静默忽略

    async def disconnect(self) -> None:
        """关闭 HTTP 连接。

        关闭 httpx 客户端，释放连接池资源。
        """
        self._connected = False
        if hasattr(self, '_client'):  # 检查 _client 是否已创建（防止从未连接就断开）
            await self._client.aclose()
        logger.info("mcp.http_sse_client.disconnected")

    def is_connected(self) -> bool:
        """检查连接状态。

        Returns:
            True 表示 _client 已创建且连接标志为 True
        """
        return self._connected

    def _next_id(self) -> int:
        """生成下一个请求 ID。

        Returns:
            递增的请求 ID
        """
        self._request_id += 1
        return self._request_id