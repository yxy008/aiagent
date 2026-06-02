"""客户端传输层抽象基类 — MCP 客户端的传输层接口。

本文件定义了 MCP 客户端传输层的抽象接口（ABC），每种传输实现对应一种连接方式：

- StdioClientTransport: 启动子进程，通过 stdin/stdout 通信
- HttpSseClientTransport: POST 请求 + SSE 接收响应
- WebSocketClientTransport: 全双工 WebSocket 连接

在 MCP 协议栈中的角色：
  本层位于 JSON-RPC 消息层之下，负责实际的连接建立和消息发送。
  MCPClient 通过 ClientTransport 接口与传输层交互，不关心底层传输细节。

五个抽象方法：
  - connect(): 建立传输连接（如启动子进程、建立 WebSocket 连接）
  - send_request(): 发送 JSON-RPC 请求并等待响应
  - send_notification(): 发送单向通知（不等待响应）
  - disconnect(): 关闭传输连接
  - is_connected(): 检查连接是否存活
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from src.mcp.protocol.jsonrpc import JSONRPCRequest, JSONRPCResponse, JSONRPCNotification


class ClientTransport(ABC):
    """MCP 客户端通信的抽象传输层。

    所有具体传输实现都必须继承此类并实现五个抽象方法。

    每种实现处理不同的线路协议：
    - StdioClientTransport: 启动子进程，通过 stdin/stdout 使用 JSON-RPC 行协议通信
    - HttpSseClientTransport: 通过 HTTP POST 发送请求，SSE 接收响应
    - WebSocketClientTransport: 全双工 WebSocket 帧通信
    """

    @abstractmethod
    async def connect(self) -> None:
        """建立传输连接。

        对于 stdio：启动服务器子进程
        对于 HTTP：创建 httpx 客户端
        对于 WebSocket：建立 WebSocket 连接
        """
        ...

    @abstractmethod
    async def send_request(self, request: JSONRPCRequest) -> JSONRPCResponse:
        """发送 JSON-RPC 请求并等待响应。

        这是一个请求-响应模式的同步调用：
        发送请求后阻塞直到收到对应的响应（通过 id 匹配）。

        Args:
            request: JSON-RPC 请求对象

        Returns:
            对应的 JSON-RPC 响应对象
        """
        ...

    @abstractmethod
    async def send_notification(self, notification: JSONRPCNotification) -> None:
        """发送单向通知（不期待响应）。

        通知没有 id，发送后立即返回。

        Args:
            notification: JSON-RPC 通知对象
        """
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """关闭传输连接。

        清理所有资源：关闭连接、终止子进程、取消待处理请求等。
        """
        ...

    @abstractmethod
    def is_connected(self) -> bool:
        """检查传输层当前是否处于连接状态。

        Returns:
            True 表示连接正常，False 表示已断开
        """
        ...