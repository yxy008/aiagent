"""Stdio 客户端传输层 — 将 MCP 服务器作为子进程启动并通过 stdin/stdout 通信。

本文件实现了 MCP 客户端的标准输入/输出传输层。
与服务器端的 StdioServerTransport 对应，但角色相反：
服务器端从 stdin 读取、写入 stdout；
客户端端启动子进程，写入子进程的 stdin，从子进程的 stdout 读取。

线路协议：
  每行一条完整的 JSON-RPC 消息，以换行符结尾。
  与服务器端使用相同的"行协议"。

工作流程：
  1. connect(): 启动服务器子进程（subprocess.Popen）
  2. 通过子进程 stdin 发送 JSON-RPC 请求
  3. 从子进程 stdout 读取 JSON-RPC 响应
  4. 子进程 stderr 重定向到日志（便于调试）
  5. disconnect(): 终止子进程并清理资源

异步响应匹配：
  使用 _pending_requests 字典（request id → Future）来匹配请求和响应。
  后台线程 _reader_thread 持续从 stdout 读取响应并 resolve 对应的 Future。

注意：
  Windows 上 asyncio.subprocess 底层调用 loop.subprocess_exec/shell，
  而 _make_subprocess_transport 在某些 Python 3.13 构建中直接 raise NotImplementedError。
  因此使用 subprocess.Popen 同步启动子进程，管道读写完全在线程中处理，
  避免 asyncio 和 Popen 管道之间的 IOCP 冲突。
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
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


def _start_subprocess(command: str, args: list[str], env: dict[str, str] | None) -> subprocess.Popen[bytes]:
    """同步启动子进程（在线程中执行，绕过 asyncio.subprocess 的 NotImplementedError）。"""
    cmd = [command, *args]
    logger.info("mcp.stdio_client.launching", command=" ".join(cmd))

    sub_env = dict(os.environ)
    if env:
        sub_env.update(env)

    popen = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=sub_env,
        bufsize=0,
    )
    return popen


class _ReaderThread:
    """在后台线程中持续读取子进程 stdout，将读取到的消息通过回调发送给主线程。"""

    def __init__(self, popen: subprocess.Popen[bytes], send_callback):
        self._popen = popen
        self._send_callback = send_callback
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="mcp-stdio-reader")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        stdout = self._popen.stdout
        if not stdout:
            return
        try:
            while not self._stop_event.is_set():
                line = stdout.readline()
                if not line:
                    logger.warning("mcp.stdio_client.eof")
                    break
                try:
                    message = JSONRPCMessage.from_json(line)
                    self._send_callback(message)
                except Exception as e:
                    logger.warning("mcp.stdio_client.parse_error", error=str(e))
        except Exception as e:
            if not self._stop_event.is_set():
                logger.error("mcp.stdio_client.read_error", error=str(e))


class _StderrThread:
    """在后台线程中持续读取子进程 stderr 并记录日志。"""

    def __init__(self, popen: subprocess.Popen[bytes]):
        self._popen = popen
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="mcp-stdio-stderr")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        stderr = self._popen.stderr
        if not stderr:
            return
        try:
            while not self._stop_event.is_set():
                line = stderr.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").strip()
                if text:
                    logger.debug("mcp.server.stderr", text=text)
        except Exception:
            pass


class StdioClientTransport(ClientTransport):
    """启动 MCP 服务器子进程并通过 stdin/stdout 通信。

    管道读写通过独立线程处理，避免 asyncio 和 Popen 的 IOCP 冲突。
    """

    def __init__(
        self,
        command: str = sys.executable,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
    ):
        self.command = command
        self.args = args or []
        self.env = env

        self._process: subprocess.Popen[bytes] | None = None
        self._connected = False
        self._pending_requests: dict[int | str, asyncio.Future[JSONRPCResponse]] = {}
        self._request_id = 0

        self._stdin_lock = threading.Lock()
        self._reader_thread: _ReaderThread | None = None
        self._stderr_thread: _StderrThread | None = None

        # 用于跨线程唤醒主线程事件循环的通道
        self._wake_event = threading.Event()
        self._wake_loop: asyncio.AbstractEventLoop | None = None

    def _on_message(self, message: JSONRPCMessage) -> None:
        """后台线程回调：收到响应后通过 run_coroutine_threadsafe 设置 Future 结果。"""
        if isinstance(message, JSONRPCResponse):
            future = self._pending_requests.pop(message.id, None)
            if future and not future.done():
                # 确保在主线程中 set_result
                loop = self._wake_loop
                if loop and loop.is_running():
                    asyncio.run_coroutine_threadsafe(self._resolve_future(future, message), loop)
                else:
                    # 主线程没在跑事件循环，直接 set（不应该发生，但做防御）
                    future.set_result(message)

    async def _resolve_future(self, future: asyncio.Future[JSONRPCResponse], result: JSONRPCResponse) -> None:
        """在事件循环线程中安全地设置 Future 结果。"""
        if not future.done():
            future.set_result(result)

    async def connect(self) -> None:
        """启动服务器子进程并建立 stdin/stdout 管道连接。"""
        self._wake_loop = asyncio.get_running_loop()

        loop = asyncio.get_running_loop()
        self._process = await loop.run_in_executor(None, _start_subprocess, self.command, self.args, self.env)

        await asyncio.sleep(0.3)
        if self._process.poll() is not None:
            stderr_output = ""
            if self._process.stderr:
                try:
                    stderr_output = self._process.stderr.read().decode("utf-8", errors="replace").strip()
                except Exception:
                    pass
            raise JSONRPCError(
                -32096,
                f"MCP 服务器子进程立即退出 (returncode={self._process.returncode})",
                {"stderr": stderr_output, "command": " ".join([self.command, *self.args])},
            )

        self._connected = True

        self._reader_thread = _ReaderThread(self._process, self._on_message)
        self._reader_thread.start()
        self._stderr_thread = _StderrThread(self._process)
        self._stderr_thread.start()

    async def send_request(self, request: JSONRPCRequest) -> JSONRPCResponse:
        """发送 JSON-RPC 请求并等待匹配的响应。"""
        if not self._process or not self._process.stdin or not self._connected:
            raise JSONRPCError(-32098, "Transport not connected")

        future: asyncio.Future[JSONRPCResponse] = asyncio.Future()
        self._pending_requests[request.id] = future

        data = request.to_json()
        with self._stdin_lock:
            self._process.stdin.write(data)
            self._process.stdin.flush()

        try:
            return await asyncio.wait_for(future, timeout=30.0)
        except asyncio.TimeoutError:
            self._pending_requests.pop(request.id, None)
            raise JSONRPCError(-32095, "Request timed out", {"method": request.method})

    async def send_notification(self, notification: JSONRPCNotification) -> None:
        """发送单向通知（发送即忘）。"""
        if not self._process or not self._process.stdin or not self._connected:
            return

        data = notification.to_json()
        with self._stdin_lock:
            self._process.stdin.write(data)
            self._process.stdin.flush()

    async def disconnect(self) -> None:
        """断开连接，终止子进程并清理所有待处理请求。"""
        self._connected = False

        if self._reader_thread:
            self._reader_thread.stop()
            self._reader_thread = None
        if self._stderr_thread:
            self._stderr_thread.stop()
            self._stderr_thread = None

        if self._process:
            try:
                self._process.stdin.close()
            except Exception:
                pass
            try:
                self._process.wait(timeout=5)
            except Exception:
                try:
                    self._process.kill()
                except Exception:
                    pass
                try:
                    self._process.wait()
                except Exception:
                    pass

        for future in self._pending_requests.values():
            if not future.done():
                future.set_exception(JSONRPCError(-32098, "Connection closed"))
        self._pending_requests.clear()

        logger.info("mcp.stdio_client.disconnected")

    def is_connected(self) -> bool:
        """检查连接状态。"""
        return self._connected and self._process is not None and self._process.poll() is None

    def _next_id(self) -> int:
        """生成下一个请求 ID。"""
        self._request_id += 1
        return self._request_id
