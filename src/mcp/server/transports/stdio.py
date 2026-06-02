"""Stdio 传输层 — 通过 stdin/stdout 进行 JSON-RPC 通信。

本文件实现了 MCP 服务器的标准输入/输出传输层，
是 MCP 协议中最基础和常用的传输方式（Claude Desktop 默认使用此方式）。

线路协议：
  - 读取：stdin → 逐行解析每行为 JSON-RPC 消息
  - 写入：stdout ← 每条 JSON-RPC 消息作为单独一行
  - stderr 可用于服务器端日志输出（不影响协议通信）

每行是一条完整的 JSON-RPC 2.0 消息，以换行符结尾。
这种"行协议"设计使得解析器实现简单且健壮。

适用场景：
  - Claude Desktop 集成（作为 MCP 子进程运行）
  - 本地脚本自动化
  - 测试和开发调试

架构要点：
  - 使用 asyncio.StreamReader 异步读取 stdin
  - 使用 sys.stdout.buffer 直接写入 stdout（避免 print 函数的缓冲问题）
  - 使用 asyncio.Lock 保护写入操作，防止并发写入导致消息交错
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import AsyncIterator

import structlog

from src.mcp.protocol.jsonrpc import (
    JSONRPCMessage,
    JSONRPCNotification,
    JSONRPCRequest,
    JSONRPCResponse,
)
from src.mcp.server.transports.base import SendResponse, ServerTransport

logger = structlog.get_logger(__name__)  # 结构化日志记录器


class StdioServerTransport(ServerTransport):
    """从 stdin 读取 JSON-RPC 消息，通过 stdout 写入响应。

    专为本地子进程模式设计（如 Claude Desktop 通过 stdio 与 MCP 服务器通信）。
    """

    def __init__(self):
        """初始化 stdio 传输层。

        初始化异步读取器、写入锁等基础设施。
        """
        self._running = False  # 传输层运行状态
        self._reader: asyncio.StreamReader | None = None  # stdin 异步读取器
        self._writer: asyncio.StreamWriter | None = None  # stdout 写入器（当前未使用，直接用 sys.stdout）
        self._writer_lock = asyncio.Lock()  # 写入锁：确保 stdout 写入的原子性

    async def start(self) -> AsyncIterator[tuple[JSONRPCRequest | JSONRPCNotification, SendResponse]]:
        """启动 stdio 传输层，开始从 stdin 读取消息。

        主循环：
          1. 将 sys.stdin 包装为 asyncio.StreamReader
          2. 循环读取每一行（0.5 秒超时轮询）
          3. 解析为 JSON-RPC 消息并 yield

        Yield:
            (message, self._send_response) 元组：
            - message: 解析后的 Request 或 Notification
            - self._send_response: 响应发送回调
        """
        self._running = True
        loop = asyncio.get_event_loop()

        # 将 sys.stdin 连接到 asyncio 读取流
        # 这样可以用异步方式读取标准输入的行
        reader = asyncio.StreamReader()
        await loop.connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader),
            sys.stdin,
        )

        self._reader = reader

        # 对于写入操作，直接使用 sys.stdout.buffer（不使用 StreamWriter）
        # 这样更简单且避免了 asyncio 写入器的缓冲问题
        self._writer = None  # 直接写入 stdout

        logger.info("mcp.stdio_transport.started")

        try:
            while self._running:
                try:
                    # 带超时的行读取：0.5 秒轮询间隔
                    # 这允许我们在等待时检查 _running 状态
                    line = await asyncio.wait_for(
                        reader.readline(),
                        timeout=0.5,  # 轮询间隔
                    )
                except asyncio.TimeoutError:
                    # 超时不是错误，只是没有新数据到达，继续下一轮
                    continue

                if not line:
                    # EOF — stdin 已关闭（父进程终止或管道断开）
                    logger.info("mcp.stdio_transport.eof")
                    break

                try:
                    # 尝试将读到的行解析为 JSON-RPC 消息
                    message = JSONRPCMessage.from_json(line)
                except Exception as e:
                    # 解析失败：记录警告并跳过此消息（协议健壮性）
                    # JSON-RPC 规范允许忽略无法解析的消息
                    logger.warning("mcp.stdio_transport.parse_error", error=str(e))
                    continue

                # 只将 Request 和 Notification 传递给上层
                # Response 不会从服务器端 stdin 到达（Response 由服务器发送）
                if isinstance(message, (JSONRPCRequest, JSONRPCNotification)):
                    yield (message, self._send_response)

        finally:  # 确保在退出时设置停止状态
            self._running = False

    async def _send_response(self, response: JSONRPCResponse) -> None:
        """将响应写入 stdout。

        使用 asyncio.Lock 确保并发写入的原子性，
        避免多个响应内容在 stdout 中交错。

        Args:
            response: 要发送的 JSON-RPC 响应对象
        """
        async with self._writer_lock:  # 获取写入锁
            data = response.to_json()
            try:
                # 直接写入 stdout 的底层缓冲区
                sys.stdout.buffer.write(data)
                sys.stdout.buffer.flush()  # 确保立即刷新到管道
            except Exception as e:
                logger.error("mcp.stdio_transport.write_error", error=str(e))

    async def send_notification(self, notification: JSONRPCNotification) -> None:
        """通过 stdout 向客户端发送通知。

        与 _send_response 类似，但通知不关联任何请求。

        Args:
            notification: JSON-RPC 通知对象
        """
        async with self._writer_lock:  # 获取写入锁
            data = notification.to_json()
            try:
                sys.stdout.buffer.write(data)
                sys.stdout.buffer.flush()
            except Exception as e:
                logger.error("mcp.stdio_transport.notify_error", error=str(e))

    async def stop(self) -> None:
        """停止传输层。

        设置 _running 为 False 以退出主循环。
        """
        self._running = False
        logger.info("mcp.stdio_transport.stopped")