"""WebSocket 客户端传输层 — 通过全双工 WebSocket 连接 MCP 服务器。

本文件实现了 MCP 客户端的 WebSocket 传输层。
WebSocket 提供全双工、低延迟的持久连接，适合需要实时双向通信的场景。

协议模式：
  每条 WebSocket 消息是一条完整的 JSON-RPC 消息。
  传输层负责 WebSocket 连接管理和消息收发。

与 stdio/HTTP+SSE 的对比：
  - stdio: 本地子进程，请求-响应交替
  - HTTP+SSE: 半双工，每个请求独立 HTTP 往返
  - WebSocket: 全双工持久连接，适合高频交互

异步响应匹配：
  使用 _pending_requests 字典（id → Future）匹配请求和响应。
  后台任务 _read_messages 持续从 WebSocket 接收消息并 resolve 对应的 Future。

依赖：
  需要安装 websockets 库：pip install websockets
"""

from __future__ import annotations

import json
from typing import Any

import structlog

from src.mcp.protocol.jsonrpc import (
    JSONRPCMessage,
    JSONRPCNotification,
    JSONRPCRequest,
    JSONRPCResponse,
)
from src.mcp.protocol.errors import JSONRPCError
from src.mcp.client.transports.base import ClientTransport

logger = structlog.get_logger(__name__)


class WebSocketClientTransport(ClientTransport):
    """通过 WebSocket 全双工连接 MCP 服务器。

    支持同时收发 JSON-RPC 消息，适用于实时交互场景。
    """

    def __init__(self, url: str = "ws://localhost:9001/ws"):
        """初始化 WebSocket 客户端传输层。

        Args:
            url: WebSocket 服务器 URL，默认 "ws://localhost:9001/ws"
        """
        self.url = url
        self._ws: Any = None  # WebSocket 连接对象
        self._connected = False  # 连接状态
        # 待处理请求：id → Future，用于异步匹配请求与响应
        self._pending_requests: dict[int | str, asyncio.Future[JSONRPCResponse]] = {}
        self._request_id = 0  # 请求 ID 计数器
        self._reader_task: asyncio.Task[Any] = None  # 后台消息读取任务  # type: ignore[annotation-unchecked]

    async def connect(self) -> None:
        """建立 WebSocket 连接。

        会尝试导入 websockets 库，如果未安装则抛出错误。
        连接成功后启动后台消息读取任务。
        """
        import asyncio
        try:
            import websockets  # 尝试导入，如果不存在则引导用户安装
        except ImportError:  # websockets 库未安装
            raise JSONRPCError(-32097, "websockets package required: pip install websockets")

        self._ws = await websockets.connect(self.url)  # 建立 WebSocket 连接
        self._connected = True
        # 启动后台任务：持续从 WebSocket 读取消息
        self._reader_task = asyncio.create_task(self._read_messages())
        logger.info("mcp.ws_client.connected", url=self.url)

    async def _read_messages(self) -> None:
        """后台任务：持续从 WebSocket 连接读取消息。

        收到消息后：
        - Response → 根据 id 找到对应的 Future 并 resolve
        - 其他类型 → 目前忽略

        当连接断开或出错时自动退出循环。
        """
        while self._connected and self._ws:
            try:
                raw = await self._ws.recv()  # 接收 WebSocket 消息
            except Exception:
                # WebSocket 连接断开或出错
                self._connected = False
                break

            try:
                message = JSONRPCMessage.from_json(raw)
            except Exception:
                # 解析失败，跳过此消息
                continue

            # 收到响应：匹配到对应请求的 Future
            if isinstance(message, JSONRPCResponse):
                future = self._pending_requests.pop(message.id, None)
                if future and not future.done():  # 防止重复 resolve
                    future.set_result(message)

    async def send_request(self, request: JSONRPCRequest) -> JSONRPCResponse:
        """发送 JSON-RPC 请求并等待响应。

        流程：
          1. 验证连接状态
          2. 创建 Future 并注册
          3. 通过 WebSocket 发送请求
          4. 等待 Future 被后台任务 resolve（最多 30 秒超时）

        Args:
            request: JSON-RPC 请求对象

        Returns:
            匹配的 JSON-RPC 响应对象

        Raises:
            JSONRPCError: 传输未连接或请求超时
        """
        if not self._ws or not self._connected:
            raise JSONRPCError(-32098, "Transport not connected")

        # 注册待处理请求
        future: asyncio.Future[JSONRPCResponse] = asyncio.get_event_loop().create_future()
        self._pending_requests[request.id] = future

        # 通过 WebSocket 发送请求
        await self._ws.send(request.to_json().decode("utf-8"))

        try:
            return await asyncio.wait_for(future, timeout=30.0)
        except asyncio.TimeoutError:
            # 超时：清理 Future 并抛出错误
            self._pending_requests.pop(request.id, None)
            raise JSONRPCError(-32095, "Request timed out")

    async def send_notification(self, notification: JSONRPCNotification) -> None:
        """发送单向通知。

        通过 WebSocket 发送后立即返回，不等待响应。

        Args:
            notification: JSON-RPC 通知对象
        """
        if self._ws and self._connected:
            try:
                await self._ws.send(notification.to_json().decode("utf-8"))
            except Exception:
                pass  # 发送失败静默忽略

    async def disconnect(self) -> None:
        """断开 WebSocket 连接并清理资源。

        清理步骤：
          1. 设置 _connected = False
          2. 取消后台读取任务
          3. 关闭 WebSocket 连接
        """
        self._connected = False
        if self._reader_task:
            self._reader_task.cancel()  # 取消后台消息读取任务
        if self._ws:
            await self._ws.close()  # 关闭 WebSocket 连接
        logger.info("mcp.ws_client.disconnected")

    def is_connected(self) -> bool:
        """检查 WebSocket 连接状态。

        Returns:
            True 表示连接正常
        """
        return self._connected

    def _next_id(self) -> int:
        """生成下一个请求 ID。

        Returns:
            递增的请求 ID
        """
        self._request_id += 1
        return self._request_id