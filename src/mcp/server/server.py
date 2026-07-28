"""MCP Server 核心 — 将 JSON-RPC 消息路由到对应的处理器。

本文件是 MCP 服务器的核心类，负责将来自传输层的 JSON-RPC 消息分发到对应的 handler。
它是整个 Server 端的中枢，连接了：
- 传输层（Transport）: 负责底层字节流的收发
- 生命周期处理器（LifecycleHandler）: handle initialize/ping/initialized
- 工具处理器（ToolHandler）: handle tools/list, tools/call
- 资源处理器（ResourceHandler）: handle resources/list, resources/read
- 提示模板处理器（PromptHandler）: handle prompts/list, prompts/get

设计原则：
- 传输无关：通过 ServerTransport 抽象，支持 stdio/HTTP+SSE/WebSocket
- 处理器隔离：每种能力由独立的 Handler 类负责
- 初始化保护：非生命周期方法在 initialize 完成前返回错误

请求路由流程（_handle_request）：
  1. 检查是否为生命周期方法（initialize/ping）→ LifecycleHandler
  2. 检查是否已初始化（未初始化则拒绝非生命周期请求）
  3. 检查是否为工具方法 → ToolHandler
  4. 检查是否为资源方法 → ResourceHandler
  5. 检查是否为提示模板方法 → PromptHandler
  6. 以上都不是 → 返回 METHOD_NOT_FOUND 错误

用法示例：
    server = MCPServer(name="my-server")
    server.register_tool(tool_def, handler_fn)
    await server.serve(transport)  # 阻塞直到停止
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from src.mcp.protocol.jsonrpc import (
    JSONRPCNotification,
    JSONRPCRequest,
    JSONRPCResponse,
)
from src.mcp.protocol.errors import (
    JSONRPCError,
    INTERNAL_ERROR,
    METHOD_NOT_FOUND,
    INVALID_REQUEST,
    SERVER_NOT_INITIALIZED,
)
from src.mcp.server.registry import ServerRegistry
from src.mcp.server.handlers.lifecycle import LifecycleHandler
from src.mcp.server.handlers.tools import ToolHandler
from src.mcp.server.handlers.resources import ResourceHandler
from src.mcp.server.handlers.prompts import PromptHandler
from src.mcp.server.transports.base import ServerTransport
from src.mcp.types import Capabilities, Implementation

logger = structlog.get_logger(__name__)  # 结构化日志记录器


class MCPServer:
    """MCP 服务器 — 暴露 tools、resources 和 prompts 的核心服务。

    支持通过多种传输层协议对外提供服务：
    - stdio: 本地子进程模式（Claude Desktop 风格）
    - HTTP+SSE: 网络服务模式
    - WebSocket: 全双工实时通信

    内部通过 ServerRegistry 管理所有注册的工具/资源/提示模板，
    通过各个 Handler 处理对应的 JSON-RPC 方法。
    """

    def __init__(
        self,
        name: str = "aiagent-mcp-server",  # 服务器名称
        version: str = "1.0.0",  # 语义化版本号
        instructions: str = "",  # 使用说明（在 initialize 响应中返回给客户端）
    ):
        self.name = name
        self.version = version
        self.instructions = instructions

        # 工具/资源/提示模板的注册中心
        self.registry = ServerRegistry()
        # 默认能力声明：支持工具（如有需要可扩展 resources/prompts）
        self.capabilities = Capabilities(tools=True)

        # ── 各子处理器初始化 ──
        # 生命周期处理器：管理 initialize/ping/initialized 流程
        self._lifecycle = LifecycleHandler(
            server_info=Implementation(name, version),
            capabilities=self.capabilities,
        )
        # 工具处理器：处理 tools/list 和 tools/call
        self._tool_handler = ToolHandler(self.registry)
        # 资源处理器：处理 resources/list 和 resources/read
        self._resource_handler = ResourceHandler(self.registry)
        # 提示模板处理器：处理 prompts/list 和 prompts/get
        self._prompt_handler = PromptHandler(self.registry)

        self._transport: ServerTransport | None = None  # 当前使用的传输层
        self._running = False  # 服务器运行状态标志

    def register_tool(
        self,
        name: str,
        description: str,
        handler: Any,
        input_schema: dict[str, Any] | None = None,
    ) -> None:
        """注册一个工具，客户端可以通过 tools/list 发现并通过 tools/call 调用。

        Args:
            name: 工具名称
            description: 工具功能描述
            handler: 工具处理器函数（同步或异步均可）
            input_schema: 输入参数的 JSON Schema 定义（可选）
        """
        from src.mcp.types import MCPTool
        tool = MCPTool(name=name, description=description, input_schema=input_schema)
        self.registry.register_tool(tool, handler)

    def register_resource(self, uri: str, name: str, description: str, content: str) -> None:
        """注册一个静态资源，客户端可以通过 resources/read 读取。

        Args:
            uri: 资源唯一标识符
            name: 资源名称
            description: 资源描述
            content: 资源文本内容
        """
        from src.mcp.types import Resource
        resource = Resource(uri=uri, name=name, description=description)
        self.registry.register_resource(resource, lambda: content)  # lambda 捕获 content 作为闭包

    def register_prompt(self, name: str, description: str, handler: Any) -> None:
        """注册一个提示模板，客户端可以通过 prompts/get 获取。

        Args:
            name: 提示模板名称
            description: 模板描述
            handler: 提示模板处理器函数
        """
        from src.mcp.types import Prompt
        prompt = Prompt(name=name, description=description)
        self.registry.register_prompt(prompt, handler)

    async def serve(self, transport: ServerTransport) -> None:
        """启动服务器并开始在指定传输层上处理请求。阻塞直到停止。

        主循环流程：
          1. 调用 transport.start() 开始监听
          2. 对每个传入消息：
             - 如果是 Request → 调用 _handle_request 处理，通过 send_response 发送响应
             - 如果是 Notification → 调用 _handle_notification 处理（不回复）
          3. 退出时 always 执行 finally 中的清理逻辑

        Args:
            transport: 服务器传输层实现（stdio/HTTP/WebSocket）
        """
        self._transport = transport
        self._running = True
        logger.info("mcp.server.starting", name=self.name, version=self.version)

        try:
            # 启动传输层并迭代收到的消息
            # transport.start() 是一个异步生成器，每次 yield 一个 (message, send_response) 元组
            async for message, send_response in transport.start():
                if isinstance(message, JSONRPCRequest):  # 请求需要回复
                    response = await self._handle_request(message)
                    await send_response(response)
                elif isinstance(message, JSONRPCNotification):  # 通知不需要回复
                    await self._handle_notification(message)
        finally:  # 无论正常退出还是异常退出，都确保清理状态
            self._running = False
            logger.info("mcp.server.stopped")

    async def serve_stdio(self) -> None:
        """便捷方法：通过 stdin/stdout 启动服务（Claude Desktop 模式）。

        不需要手动创建 transport，直接使用 StdioServerTransport。
        """
        from src.mcp.server.transports.stdio import StdioServerTransport
        await self.serve(StdioServerTransport())

    async def serve_http(self, port: int = 9000, host: str = "0.0.0.0") -> None:
        """便捷方法：通过 HTTP+SSE 启动服务（网络模式）。

        内部创建 HttpSseServerTransport 并启动 FastAPI + uvicorn 服务器，
        监听端口接收 JSON-RPC 请求。

        Args:
            port: 监听端口，默认 9000
            host: 绑定主机，默认 "0.0.0.0"
        """
        from fastapi import FastAPI, Request
        from fastapi.responses import JSONResponse, StreamingResponse
        import uvicorn

        from src.mcp.server.transports.http_sse import HttpSseServerTransport
        from src.mcp.protocol.jsonrpc import JSONRPCMessage

        transport = HttpSseServerTransport(host=host, port=port)
        app = FastAPI(title=f"{self.name}-http")

        @app.post("/mcp")
        async def handle_mcp(request: Request) -> JSONResponse:
            """处理 MCP JSON-RPC 请求。"""
            body = await request.json()
            message = JSONRPCMessage.from_dict(body)
            response = await transport.enqueue_request(message)
            if response is None:
                # 通知消息无需响应
                return JSONResponse({"status": "accepted"})
            return JSONResponse(response.to_dict())

        @app.get("/sse")
        async def handle_sse() -> StreamingResponse:
            """SSE 端点：流式推送服务器通知。"""
            import asyncio as _asyncio
            queue: _asyncio.Queue[dict[str, Any]] = _asyncio.Queue()
            transport._sse_queues.append(queue)

            async def event_stream():
                try:
                    while True:
                        try:
                            data = await _asyncio.wait_for(queue.get(), timeout=15.0)
                            yield f"data: {__import__('json').dumps(data, ensure_ascii=False)}\n\n"
                        except _asyncio.TimeoutError:
                            # 心跳保活
                            yield ": heartbeat\n\n"
                except Exception:
                    pass
                finally:
                    if queue in transport._sse_queues:
                        transport._sse_queues.remove(queue)

            return StreamingResponse(event_stream(), media_type="text/event-stream")

        # 后台启动 server 核心处理循环
        server_task = asyncio.create_task(self.serve(transport))

        config = uvicorn.Config(app, host=host, port=port, log_level="info")
        server = uvicorn.Server(config)

        try:
            await server.serve()
        finally:
            server_task.cancel()
            try:
                await server_task
            except (asyncio.CancelledError, Exception):
                pass

    async def serve_ws(self, port: int = 9001, host: str = "0.0.0.0") -> None:
        """便捷方法：通过 WebSocket 启动服务（全双工模式）。

        内部创建 WebSocketServerTransport 并启动 FastAPI + uvicorn 服务器，
        监听 WebSocket 端口接收 JSON-RPC 消息。

        Args:
            port: 监听端口，默认 9001
            host: 绑定主机，默认 "0.0.0.0"
        """
        from fastapi import FastAPI, WebSocket, WebSocketDisconnect
        import uvicorn

        from src.mcp.server.transports.websocket import WebSocketServerTransport

        transport = WebSocketServerTransport(host=host, port=port)
        app = FastAPI(title=f"{self.name}-ws")

        @app.websocket("/ws")
        async def handle_ws(websocket: WebSocket) -> None:
            """处理 WebSocket 连接。"""
            await websocket.accept()
            # 将活跃连接注入 transport，供 send_notification 使用
            transport._ws = websocket

            try:
                while True:
                    raw = await websocket.receive_text()
                    response = await transport.feed_message(raw)
                    if response is not None:
                        await websocket.send_json(response.to_dict())
            except WebSocketDisconnect:
                transport._ws = None
            except Exception:
                transport._ws = None

        # 后台启动 server 核心处理循环
        server_task = asyncio.create_task(self.serve(transport))

        config = uvicorn.Config(app, host=host, port=port, log_level="info")
        server = uvicorn.Server(config)

        try:
            await server.serve()
        finally:
            server_task.cancel()
            try:
                await server_task
            except (asyncio.CancelledError, Exception):
                pass

    async def _handle_request(self, request: JSONRPCRequest) -> JSONRPCResponse:
        """将传入的 JSON-RPC 请求路由到正确的处理器。

        路由逻辑（按优先级依次判断）：
          1. 生命周期方法（initialize/ping）→ LifecycleHandler（不需要初始化）
          2. 非生命周期方法必须先完成初始化，否则返回 SERVER_NOT_INITIALIZED
          3. 工具方法 → ToolHandler
          4. 资源方法 → ResourceHandler
          5. 提示模板方法 → PromptHandler
          6. 未知方法 → METHOD_NOT_FOUND

        异常处理：
          - JSONRPCError: 直接转换为错误响应返回
          - 其他异常: 包装为 INTERNAL_ERROR 返回，记录日志

        Args:
            request: JSON-RPC 请求对象

        Returns:
            JSON-RPC 响应对象（成功或错误）
        """
        try:
            # --- 生命周期方法（initialize 不需要已初始化状态） ---
            if self._lifecycle.can_handle(request.method):
                result = await self._lifecycle.handle(request.method, request.params)
                return request.create_response(result)

            # --- 非生命周期方法必须先完成 initialize 握手 ---
            if not self._lifecycle.is_initialized:
                return request.create_error(SERVER_NOT_INITIALIZED)

            # --- 工具相关方法 ---
            if self._tool_handler.can_handle(request.method):
                result = await self._tool_handler.handle(request.method, request.params)
                return request.create_response(result)

            # --- 资源相关方法 ---
            if self._resource_handler.can_handle(request.method):
                result = await self._resource_handler.handle(request.method, request.params)
                return request.create_response(result)

            # --- 提示模板相关方法 ---
            if self._prompt_handler.can_handle(request.method):
                result = await self._prompt_handler.handle(request.method, request.params)
                return request.create_response(result)

            # --- 未知方法 ---
            return request.create_error(METHOD_NOT_FOUND)

        except JSONRPCError as e:  # JSON-RPC 协议级错误，直接返回
            return request.create_error(e)
        except Exception as e:  # 未预期的内部错误，包装为 INTERNAL_ERROR
            logger.error("mcp.server.unhandled_error", error=str(e), method=request.method)
            return request.create_error(
                JSONRPCError(
                    INTERNAL_ERROR.code,
                    f"Internal error: {e}",
                    {"detail": str(e)},
                )
            )

    async def _handle_notification(self, notification: JSONRPCNotification) -> None:
        """处理单向通知（无需响应）。

        目前支持的通知类型：
          - notifications/initialized: 客户端通知服务器它已就绪
          - notifications/cancelled: 客户端取消了一个进行中的请求（当前忽略）

        Args:
            notification: JSON-RPC 通知对象
        """
        if notification.method == "notifications/initialized":
            # 客户端确认就绪，标记服务器为已初始化状态
            await self._lifecycle.handle(notification.method, notification.params)
        elif notification.method == "notifications/cancelled":
            # 客户端取消了某个请求 — 当前忽略（未来可实现请求取消）
            pass
        else:
            # 未知通知类型，记录调试日志但不报错
            logger.debug("mcp.server.unknown_notification", method=notification.method)

    async def stop(self) -> None:
        """优雅关闭服务器。

        设置 _running 为 False 停止主循环，然后关闭传输层连接。
        """
        self._running = False
        if self._transport:
            await self._transport.stop()