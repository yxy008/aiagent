"""Server 传输层抽象基类 — MCP 服务器的传输层接口。

本文件定义了 MCP 服务器传输层的抽象接口（ABC），每种传输方式实现不同的线路协议：

- StdioTransport: stdin/stdout JSON 行协议（本地子进程模式，Claude Desktop 风格）
- HttpSseTransport: POST 请求 + SSE 流式推送（网络服务模式）
- WebSocketTransport: 全双工 JSON-RPC 帧（浏览器 Agent 模式）

在 MCP 协议栈中的角色：
  本层位于 JSON-RPC 消息层之下，负责实际的字节流收发。
  Server 核心通过 ServerTransport 接口与传输层交互，不关心底层传输方式。

生命周期：
  1. transport.start() — 开始监听，返回异步生成器
  2. 对每个传入消息：yield (message, send_response_fn)
  3. transport.stop() — 优雅关闭

SendResponse 类型别名：
  一个异步回调函数，接收 JSONRPCResponse 并将其发送回客户端。
  注意：对于通知（Notification），send_response 不应被调用（也没有效果）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, AsyncIterator

from src.mcp.protocol.jsonrpc import JSONRPCRequest, JSONRPCResponse, JSONRPCNotification


class ServerTransport(ABC):
    """MCP 服务器通信的抽象传输层。

    所有具体传输实现都必须继承此类并实现三个抽象方法。

    生命周期：
        1. transport.start() — 开始监听传入消息
        2. 对每个传入消息：yield (message, send_response_fn)
           - message: JSONRPCRequest 或 JSONRPCNotification
           - send_response_fn: 仅对 Request 有效，用于发回响应
        3. transport.stop() — 清理关闭
    """

    @abstractmethod
    async def start(self) -> AsyncIterator[tuple[JSONRPCRequest | JSONRPCNotification, "SendResponse"]]:
        """启动传输层并生成传入的消息。

        这是一个异步生成器（async generator），Server 核心通过 async for 迭代。
        每次 yield 提供一个 (消息, 响应回调) 的元组：
        - 消息：解析后的 Request 或 Notification 对象
        - 响应回调：用于将 Response 发送回客户端的异步函数

        Returns:
            异步迭代器，每次产出 (message, send_response_fn) 元组
        """
        ...

    @abstractmethod
    async def send_notification(self, notification: JSONRPCNotification) -> None:
        """向客户端发送单向通知（不需要等待响应）。

        用于服务器主动推送通知的场景。

        Args:
            notification: JSON-RPC 通知对象
        """
        ...

    @abstractmethod
    async def stop(self) -> None:
        """优雅关闭传输层。

        清理所有资源（连接、缓冲区、文件描述符等）。
        """
        ...


# 响应回调类型别名
# 异步可调用对象，接收 JSONRPCResponse 并将其发送回客户端
SendResponse = Any  # async callable: (JSONRPCResponse) -> None