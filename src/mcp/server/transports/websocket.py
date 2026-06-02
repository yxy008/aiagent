"""WebSocket 传输层 — 通过 WebSocket 全双工连接进行 MCP 通信。

本文件实现了 MCP 服务器的 WebSocket 传输层。
WebSocket 提供全双工、低延迟的持久连接，适用于需要实时双向通信的场景。

协议模式：
  每条 WebSocket 消息是一条完整的 JSON-RPC 消息。
  WebSocket 框架负责消息帧的分割和重组。

与 stdio/HTTP+SSE 的比较：
  - stdio: 单双工（请求-响应交替），仅本地
  - HTTP+SSE: 半双工（POST 发请求，SSE 收响应），支持网络
  - WebSocket: 全双工（同时双向通信），支持网络

架构要点：
  - 使用内部 asyncio.Queue 解耦 WebSocket 消息接收和 MCP 处理
  - feed_message() 由 WebSocket handler 调用，将消息入队
  - 响应通过 Future 异步返回给调用方
  - send_notification() 直接通过 WebSocket 发送

适用场景：
  - 浏览器中的 Agent 应用
  - 需要服务器主动推送的实时场景
  - 多客户端并发连接
"""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator

import structlog

from src.mcp.protocol.jsonrpc import (
    JSONRPCMessage,
    JSONRPCNotification,
    JSONRPCRequest,
    JSONRPCResponse,
)
from src.mcp.server.transports.base import SendResponse, ServerTransport

logger = structlog.get_logger(__name__)


class WebSocketServerTransport(ServerTransport):
    """通过 WebSocket 全双工连接的 MCP 传输层。

    支持同时收发 JSON-RPC 消息，适用于实时交互场景。
    """

    def __init__(self, host: str = "0.0.0.0", port: int = 9001, ws_connection: Any = None):
        """初始化 WebSocket 传输层。

        Args:
            host: 绑定的主机地址
            port: 绑定的端口号
            ws_connection: 已建立的 WebSocket 连接对象（由外部框架提供）
        """
        self.host = host
        self.port = port
        self._ws = ws_connection  # WebSocket 连接对象
        self._running = False  # 运行状态标志
        # 消息队列：从 WebSocket 收到的消息入队，Server 核心消费
        self._queue: asyncio.Queue[tuple[JSONRPCRequest | JSONRPCNotification, SendResponse]] = asyncio.Queue()

    async def start(self) -> AsyncIterator[tuple[JSONRPCRequest | JSONRPCNotification, SendResponse]]:
        """启动传输层，从内部队列消费消息。

        消息由 feed_message() 方法从 WebSocket handler 注入。

        Returns:
            异步迭代器，每次 yield 一个 (message, send_response) 元组
        """
        self._running = True
        logger.info("mcp.ws_transport.started", host=self.host, port=self.port)

        while self._running:
            try:
                # 带超时轮询队列
                item = await asyncio.wait_for(self._queue.get(), timeout=0.5)
                yield item
            except asyncio.TimeoutError:
                continue

    async def feed_message(
        self, raw: str | bytes
    ) -> JSONRPCResponse | None:
        """将 WebSocket 收到的消息注入传输层。

        由 WebSocket handler 调用此方法。对于请求消息，
        会创建 Future 并等待响应（最多 60 秒超时）。

        处理流程：
          1. 解码原始消息（如果为 bytes）
          2. 解析为 JSON-RPC 消息
          3. Notification → 入队不等待响应
          4. Request → 入队并等待 Future 返回响应

        Args:
            raw: 收到的原始消息（str 或 bytes）

        Returns:
            Request 的响应；Notification 返回 None
        """
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")  # bytes → str

        message = JSONRPCMessage.from_json(raw)

        if isinstance(message, JSONRPCNotification):  # 通知：入队不等待
            await self._queue.put((message, self._noop_send))
            return None

        if isinstance(message, JSONRPCRequest):  # 请求：创建 Future 等待响应
            future: asyncio.Future[JSONRPCResponse] = asyncio.Future()

            async def send_response(response: JSONRPCResponse) -> None:
                """内部回调：将处理结果 resolve Future。"""
                if not future.done():
                    future.set_result(response)

            await self._queue.put((message, send_response))

            try:
                return await asyncio.wait_for(future, timeout=60.0)
            except asyncio.TimeoutError:  # 超时返回 None，由调用方处理
                return None

        return None  # 其他消息类型（如 JSONRPCBatch），暂不处理

    async def _noop_send(self, response: JSONRPCResponse) -> None:
        """空操作回调：用于 Notification。"""
        pass

    async def send_notification(self, notification: JSONRPCNotification) -> None:
        """通过 WebSocket 向客户端发送通知。

        仅在有活跃连接时发送。

        Args:
            notification: JSON-RPC 通知对象
        """
        if self._ws:  # 确保有活跃的 WebSocket 连接
            try:
                await self._ws.send_json(notification.to_dict())
            except Exception:
                # 发送失败（连接可能已断开），忽略
                pass

    async def stop(self) -> None:
        """停止传输层。"""
        self._running = False
        logger.info("mcp.ws_transport.stopped")