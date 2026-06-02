"""Stdio 客户端传输层 — 将 MCP 服务器作为子进程启动并通过 stdin/stdout 通信。

本文件实现了 MCP 客户端的标准输入/输出传输层。
与服务器端的 StdioServerTransport 对应，但角色相反：
服务器端从 stdin 读取、写入 stdout；
客户端端启动子进程，写入子进程的 stdin，从子进程的 stdout 读取。

线路协议：
  每行一条完整的 JSON-RPC 消息，以换行符结尾。
  与服务器端使用相同的"行协议"。

工作流程：
  1. connect(): 启动服务器子进程（asyncio.create_subprocess_exec）
  2. 通过子进程 stdin 发送 JSON-RPC 请求
  3. 从子进程 stdout 读取 JSON-RPC 响应
  4. 子进程 stderr 重定向到日志（便于调试）
  5. disconnect(): 终止子进程并清理资源

异步响应匹配：
  使用 _pending_requests 字典（request id → Future）来匹配请求和响应。
  后台任务 _read_responses 持续从 stdout 读取响应并 resolve 对应的 Future。
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

import structlog

from src.mcp.protocol.jsonrpc import (
    JSONRPCMessage,
    JSONRPCNotification,
    JSONRPCRequest,
    JSONRPCResponse,
)
from src.mcp.protocol.errors import JSONRPCError, PARSE_ERROR
from src.mcp.client.transports.base import ClientTransport

logger = structlog.get_logger(__name__)


class StdioClientTransport(ClientTransport):
    """启动 MCP 服务器子进程并通过 stdin/stdout 通信。

    服务器子进程的 stderr 会被记录到日志中用于调试。
    """

    def __init__(
        self,
        command: str = sys.executable,  # 要执行的命令（默认当前 Python 解释器）
        args: list[str] | None = None,  # 命令行参数列表
        env: dict[str, str] | None = None,  # 环境变量
    ):
        """初始化 stdio 客户端传输层。

        Args:
            command: 可执行文件路径，默认使用当前 Python 解释器
            args: 命令行参数列表
            env: 子进程环境变量字典
        """
        self.command = command
        self.args = args or []
        self.env = env

        self._process: asyncio.subprocess.Process | None = None  # 服务器子进程
        self._connected = False  # 连接状态标志
        # 待处理请求映射：id → Future，用于异步匹配请求与响应
        self._pending_requests: dict[int | str, asyncio.Future[JSONRPCResponse]] = {}
        self._reader_task: asyncio.Task[Any] | None = None  # 后台读取任务
        self._request_id = 0  # 请求 ID 计数器

    async def connect(self) -> None:
        """启动服务器子进程并建立 stdin/stdout 管道连接。

        创建三个异步管道：
        - stdin: 向服务器发送请求
        - stdout: 从服务器接收响应
        - stderr: 记录服务器日志
        """
        cmd = [self.command, *self.args]  # 组装完整的命令行
        logger.info("mcp.stdio_client.launching", command=" ".join(cmd))

        # 启动子进程，配置 stdin/stdout/stderr 管道
        self._process = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,  # 写入服务器 stdin
            stdout=asyncio.subprocess.PIPE,  # 读取服务器 stdout
            stderr=asyncio.subprocess.PIPE,  # 读取服务器 stderr
            env=self.env,  # 传递环境变量
        )

        self._connected = True

        # 启动后台任务：持续读取服务器 stdout 中的响应
        self._reader_task = asyncio.create_task(self._read_responses())
        # 启动后台任务：记录服务器 stderr 日志
        asyncio.create_task(self._log_stderr())

    async def _read_responses(self) -> None:
        """持续从服务器子进程的 stdout 读取 JSON-RPC 响应。

        每读取一行，解析为 JSON-RPC 消息：
        - 如果是 Response → 根据 id 查找对应的 Future 并 resolve
        - 其他消息类型 → 当前不处理（Notification 等由 server 发送）

        这个后台任务在整个连接生命周期中持续运行。
        """
        if not self._process or not self._process.stdout:
            return

        while self._connected:
            try:
                # 带超时读取一行，允许定期检查连接状态
                line = await asyncio.wait_for(
                    self._process.stdout.readline(),
                    timeout=0.5,
                )
            except asyncio.TimeoutError:
                # 超时只是没有新数据，继续下一轮
                continue

            if not line:
                # EOF — 子进程 stdout 已关闭（子进程终止或管道断开）
                logger.warning("mcp.stdio_client.eof")
                self._connected = False
                break

            try:
                message = JSONRPCMessage.from_json(line)
            except Exception as e:
                # 解析失败：记录警告并跳过
                logger.warning("mcp.stdio_client.parse_error", error=str(e))
                continue

            # 收到响应：根据 id 匹配到对应请求的 Future
            if isinstance(message, JSONRPCResponse):
                future = self._pending_requests.pop(message.id, None)
                if future and not future.done():  # 防止重复 resolve
                    future.set_result(message)

    async def _log_stderr(self) -> None:
        """读取并记录服务器子进程的 stderr 输出。

        将服务器端的日志输出转为客户端日志，
        使用 debug 级别避免过于冗长。
        """
        if not self._process or not self._process.stderr:
            return

        while self._connected:
            try:
                line = await asyncio.wait_for(
                    self._process.stderr.readline(),
                    timeout=0.5,
                )
            except asyncio.TimeoutError:
                continue

            if not line:
                break  # EOF

            text = line.decode("utf-8", errors="replace").strip()
            if text:  # 跳过空行
                logger.debug("mcp.server.stderr", text=text)

    async def send_request(self, request: JSONRPCRequest) -> JSONRPCResponse:
        """发送 JSON-RPC 请求并等待匹配的响应。

        流程：
          1. 验证连接状态
          2. 创建 Future 并注册到 _pending_requests
          3. 通过子进程 stdin 发送请求
          4. 等待 Future 被 _read_responses 后台任务 resolve
          5. 超时 30 秒则抛出错误

        Args:
            request: JSON-RPC 请求对象

        Returns:
            匹配的 JSON-RPC 响应对象

        Raises:
            JSONRPCError: 传输未连接或请求超时
        """
        if not self._process or not self._process.stdin or not self._connected:
            raise JSONRPCError(-32098, "Transport not connected")

        # 注册待处理请求的 Future
        future: asyncio.Future[JSONRPCResponse] = asyncio.Future()
        self._pending_requests[request.id] = future

        # 通过子进程 stdin 发送请求
        data = request.to_json()
        self._process.stdin.write(data)
        await self._process.stdin.drain()  # 确保数据已发送

        try:
            # 等待响应，最多 30 秒超时
            return await asyncio.wait_for(future, timeout=30.0)
        except asyncio.TimeoutError:
            # 超时：清理已注册的 Future 并抛出错误
            self._pending_requests.pop(request.id, None)
            raise JSONRPCError(-32095, "Request timed out", {"method": request.method})

    async def send_notification(self, notification: JSONRPCNotification) -> None:
        """发送单向通知（发送即忘）。

        通知不需要等待响应，发送后立即返回。

        Args:
            notification: JSON-RPC 通知对象
        """
        if not self._process or not self._process.stdin or not self._connected:
            return  # 静默忽略（通知不需要确认）

        data = notification.to_json()
        self._process.stdin.write(data)
        await self._process.stdin.drain()

    async def disconnect(self) -> None:
        """断开连接，终止子进程并清理所有待处理请求。

        清理步骤：
          1. 设置 _connected = False 停止后台任务
          2. 取消读取任务
          3. 关闭子进程 stdin（通知服务器退出）
          4. 等待子进程退出（最多 5 秒），超时则强制 kill
          5. 取消所有待处理请求
        """
        self._connected = False

        # 取消后台读取任务
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task  # 等待任务被取消
            except asyncio.CancelledError:
                pass

        if self._process:
            try:
                self._process.stdin.close()  # 关闭 stdin 通知子进程退出
            except Exception:
                pass
            try:
                # 等待子进程自行退出，最多 5 秒
                await asyncio.wait_for(self._process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                # 子进程未在规定时间内退出，强制 kill
                self._process.kill()
                await self._process.wait()

        # 取消所有待处理请求（通知调用方连接已断开）
        for future in self._pending_requests.values():
            if not future.done():
                future.set_exception(JSONRPCError(-32098, "Connection closed"))
        self._pending_requests.clear()

        logger.info("mcp.stdio_client.disconnected")

    def is_connected(self) -> bool:
        """检查连接状态。

        需要同时满足：_connected 标志 + 子进程存在 + 子进程未退出（returncode 为 None）。

        Returns:
            True 表示连接正常
        """
        return self._connected and self._process is not None and self._process.returncode is None

    def _next_id(self) -> int:
        """生成下一个请求 ID（客户端内部使用，当前委托给 MCPClient._next_id）。

        Returns:
            递增的请求 ID
        """
        self._request_id += 1
        return self._request_id