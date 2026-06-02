"""HTTP + SSE 传输层 — 通过 HTTP POST 和 Server-Sent Events 进行 MCP 通信。

本文件实现了 MCP 服务器的 HTTP + SSE（Server-Sent Events）传输层。
这是 MCP 协议支持的网络传输方式之一，适用于需要通过网络暴露 MCP 服务的场景。

协议模式：
  POST /mcp — 客户端通过 HTTP POST 发送 JSON-RPC 请求
  GET  /sse — 服务器通过 SSE 流推送响应和通知

与 stdio 传输层的区别：
  - stdio 是同步的行协议（请求→响应→请求→响应）
  - HTTP+SSE 是异步的：请求通过 POST 发送，响应可能通过 SSE 异步返回

架构要点：
  - 使用内部 asyncio.Queue 解耦 HTTP 请求处理和 MCP 消息处理
  - POST 请求到达后入队，Server 核心从队列中取出处理
  - 响应通过 Future 机制等待并返回给 HTTP 调用方
  - SSE 通道用于服务器主动推送通知

当前状态：参考实现，生产环境需接入 FastAPI/Starlette 等 HTTP 框架。

使用 FastAPI/Starlette 构建 HTTP 层。
"""

from __future__ import annotations

import asyncio
import json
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


class HttpSseServerTransport(ServerTransport):
    """通过 HTTP POST 接收请求 + SSE 流式推送响应的 MCP 传输层。

    适用于远程服务场景，客户端通过网络连接。
    """

    def __init__(self, host: str = "0.0.0.0", port: int = 9000):
        """初始化 HTTP+SSE 传输层。

        Args:
            host: 绑定的主机地址，默认 "0.0.0.0"（所有网络接口）
            port: 绑定的端口号，默认 9000
        """
        self.host = host
        self.port = port
        self._running = False  # 运行状态标志
        # 消息队列：HTTP POST 来的请求入队，server 核心从此队列消费
        self._queue: asyncio.Queue[tuple[JSONRPCRequest | JSONRPCNotification, SendResponse]] = asyncio.Queue()
        # SSE 客户端队列列表：每个连接的 SSE 客户端对应一个队列
        self._sse_queues: list[asyncio.Queue[dict[str, Any]]] = []
        # 待处理请求映射：request id → Future，用于异步等待响应
        self._pending_requests: dict[int | str, asyncio.Future[JSONRPCResponse]] = {}

    async def start(self) -> AsyncIterator[tuple[JSONRPCRequest | JSONRPCNotification, SendResponse]]:
        """启动传输层，从内部队列中消费请求消息。

        与 stdio 不同，这里的消息不是直接从 I/O 读取的，
        而是由 enqueue_request() 方法（由 HTTP handler 调用）放入队列。

        Returns:
            异步迭代器，每次 yield 从队列中取出的 (message, send_response) 元组
        """
        self._running = True
        logger.info("mcp.http_sse_transport.started", host=self.host, port=self.port)

        while self._running:
            try:
                # 带超时从队列取值，允许定期检查 _running 状态
                item = await asyncio.wait_for(self._queue.get(), timeout=0.5)
                yield item  # 将消息传给 Server 核心处理
            except asyncio.TimeoutError:
                # 超时不是错误，只是队列为空，继续等待
                continue

    async def enqueue_request(
        self, message: JSONRPCRequest | JSONRPCNotification
    ) -> JSONRPCResponse | None:
        """供 HTTP handler 调用：当 POST 请求到达时，将消息入队。

        处理流程：
          1. 如果是 Notification → 入队后直接返回 None（不需要响应）
          2. 如果是 Request → 创建 Future 并等待响应结果（最多 60 秒超时）

        Args:
            message: JSON-RPC 请求或通知对象

        Returns:
            Request 的响应对象；Notification 返回 None
        """
        if isinstance(message, JSONRPCNotification):
            # 通知不需要响应，入队后直接返回
            await self._queue.put((message, self._noop_send))
            return None

        # 对于 Request，设置一个 Future 来等待响应
        # Future 会在 Server 核心调用 send_response 时被 resolve
        future: asyncio.Future[JSONRPCResponse] = asyncio.Future()

        async def send_response(response: JSONRPCResponse) -> None:
            """内部回调：当 server 核心处理完毕时，将结果写入 Future。"""
            if not future.done():  # 防止重复 resolve
                future.set_result(response)

        await self._queue.put((message, send_response))

        try:
            # 等待 server 核心处理完毕，最多等待 60 秒
            return await asyncio.wait_for(future, timeout=60.0)
        except asyncio.TimeoutError:  # 超时，返回空响应
            return JSONRPCResponse(
                id=message.id,
                error=None,  # 调用方负责设置超时错误
            )

    async def _noop_send(self, response: JSONRPCResponse) -> None:
        """空操作回调：用于 Notification（不需要发送响应）。"""
        pass

    async def send_notification(self, notification: JSONRPCNotification) -> None:
        """向所有连接的 SSE 客户端广播通知。

        遍历所有 SSE 队列，将通知推送给每个客户端。

        Args:
            notification: JSON-RPC 通知对象
        """
        data = notification.to_dict()
        for queue in self._sse_queues:
            try:
                await queue.put(data)
            except Exception:
                # 某个 SSE 客户端可能已断开，跳过即可
                pass

    async def stop(self) -> None:
        """停止传输层。"""
        self._running = False
        logger.info("mcp.http_sse_transport.stopped")