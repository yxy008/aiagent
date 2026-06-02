"""JSON-RPC 2.0 标准错误码及 MCP 特定错误码定义。

本文件定义了 MCP 协议栈中所有可能的错误类型，包含两层：
1. JSON-RPC 2.0 标准错误码（-32768 到 -32000 范围）
2. MCP 特定服务端错误码（-32099 到 -32000 范围）

JSON-RPC 2.0 错误码范围说明：
  -32768 to -32000 — 预定义的协议级错误
  -32099 to -32000 — 服务端实现自定义错误（MCP 使用此范围）
  其他值 — 保留供将来使用

MCP 错误码分配：
  -32700: 解析错误（JSON 格式不合法）
  -32600: 无效请求（请求格式不符合 JSON-RPC 规范）
  -32601: 方法未找到（请求的方法不存在）
  -32602: 无效参数（参数格式或类型不正确）
  -32603: 内部错误（服务器内部异常）

MCP 特定错误：
  -32002: 服务器未初始化（在 initialize 之前调用了其他方法）
  -32001: 未知能力（请求的能力服务器不支持）
  -32000: 工具未找到（请求的工具在服务器上不存在）
  -32099: 工具执行错误（工具调用过程中发生异常）

Agent 自定义错误：
  -32098: 连接已关闭（传输层连接意外断开）
  -32097: 传输错误（HTTP/WebSocket 等传输层错误）
  -32096: 握手失败（初始化握手过程中出错）
  -32095: 超时（请求在规定时间内未得到响应）
"""

from __future__ import annotations

from typing import Any


class JSONRPCError(Exception):
    """JSON-RPC 2.0 错误对象，同时继承自 Exception 以便在代码中抛出。

    包含：
    - code: 整数错误码（如 -32600）
    - message: 简短错误描述（如 "Invalid Request"）
    - data: 可选的附加错误数据（用于调试的详细信息）
    - mcp_message: MCP 协议层面的附加消息（区别于 JSON-RPC 的 error.message）
    """

    def __init__(self, code: int, message: str, data: Any = None, mcp_message: str = ""):
        """初始化 JSON-RPC 错误。

        Args:
            code: 错误码（整数，负数表示错误，符合 JSON-RPC 规范）
            message: 简短描述
            data: 可选的附加数据（如请求上下文信息）
            mcp_message: MCP 服务器可能返回的顶级消息（附加在 error 对象之外）
        """
        self.code = code
        self.message = message
        self.data = data
        # MCP 服务器可能在 error 对象之外再返回一个顶级 message
        self.mcp_message = mcp_message

    def __str__(self) -> str:
        """格式化错误为可读字符串。

        如果有 data，则包含 data 的描述。

        Returns:
            格式化字符串，如 "[-32600] Invalid Request: {'detail': '...'}"
        """
        if self.data:  # 有附加数据时，在括号中展示
            return f"[{self.code}] {self.message}: {self.data}"
        return f"[{self.code}] {self.message}"

    def to_dict(self) -> dict[str, Any]:
        """序列化为 JSON-RPC 错误 JSON 格式。

        只有 data 不为 None 时才包含 data 字段。

        Returns:
            包含 code、message 和可选 data 的字典
        """
        d: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.data is not None:  # data 可能为 None，明确检查而不是 falsy 判断
            d["data"] = self.data
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "JSONRPCError":
        """从 JSON-RPC 错误字典反序列化。

        Args:
            data: 包含 code、message 和可选 data 的字典

        Returns:
            JSONRPCError 实例
        """
        return cls(
            code=data.get("code", -1),
            message=data.get("message", "Unknown error"),
            data=data.get("data"),
        )


class MCPErrorCode:
    """JSON-RPC 2.0 标准错误码 + MCP 特定错误码的常量集合。

    所有错误码集中定义，便于代码中引用和统一管理。
    """

    # ── JSON-RPC 2.0 标准错误（-32768 to -32000） ──

    PARSE_ERROR = -32700  # 解析错误：JSON 格式不合法
    INVALID_REQUEST = -32600  # 无效请求：请求格式不符合 JSON-RPC 2.0 规范
    METHOD_NOT_FOUND = -32601  # 方法未找到：请求的 method 不存在
    INVALID_PARAMS = -32602  # 无效参数：方法参数格式或类型不正确
    INTERNAL_ERROR = -32603  # 内部错误：服务器端未预期异常

    # ── MCP 特定服务端错误（-32099 to -32000 范围） ──

    SERVER_NOT_INITIALIZED = -32002  # 服务器未初始化：initalize 握手未完成前调用了其他方法
    UNKNOWN_CAPABILITY = -32001  # 未知能力：请求的能力服务器不支持
    TOOL_NOT_FOUND = -32000  # 工具未找到：请求的工具名称在服务器上不存在
    TOOL_EXECUTION_ERROR = -32099  # 工具执行错误：工具 handler 执行过程中抛出异常

    # ── Agent 自定义错误 ──

    CONNECTION_CLOSED = -32098  # 连接已关闭：传输层连接意外断开
    TRANSPORT_ERROR = -32097  # 传输错误：HTTP/SSE/WebSocket 通信层异常
    HANDSHAKE_FAILED = -32096  # 握手失败：initialize 阶段出错
    TIMEOUT = -32095  # 超时：请求在规定时间内没有得到响应


# ── 预构建的常用错误实例 ──
# 这些是模块级别的单例，可以在代码中直接引用，
# 避免每次使用都 new 一个 JSONRPCError 对象

PARSE_ERROR = JSONRPCError(MCPErrorCode.PARSE_ERROR, "Parse error")
"""JSON 解析错误实例"""

INVALID_REQUEST = JSONRPCError(MCPErrorCode.INVALID_REQUEST, "Invalid Request")
"""无效请求错误实例"""

METHOD_NOT_FOUND = JSONRPCError(MCPErrorCode.METHOD_NOT_FOUND, "Method not found")
"""方法未找到错误实例"""

INVALID_PARAMS = JSONRPCError(MCPErrorCode.INVALID_PARAMS, "Invalid params")
"""无效参数错误实例"""

INTERNAL_ERROR = JSONRPCError(MCPErrorCode.INTERNAL_ERROR, "Internal error")
"""内部错误实例"""

SERVER_NOT_INITIALIZED = JSONRPCError(MCPErrorCode.SERVER_NOT_INITIALIZED, "Server not initialized")
"""服务器未初始化错误实例"""


# ── 错误工厂函数 ──

def tool_not_found_error(tool_name: str) -> JSONRPCError:
    """创建"工具未找到"错误对象。

    携带被请求的工具名称作为 data，方便客户端定位问题。

    Args:
        tool_name: 未找到的工具名称

    Returns:
        包含工具名称上下文的 JSONRPCError
    """
    return JSONRPCError(
        MCPErrorCode.TOOL_NOT_FOUND,
        f"Tool not found: {tool_name}",
        {"tool_name": tool_name},  # data 中包含工具名，便于调试
    )


def tool_execution_error(detail: str) -> JSONRPCError:
    """创建"工具执行错误"错误对象。

    携带执行失败的详细描述作为 data。

    Args:
        detail: 错误详情（通常是异常信息）

    Returns:
        包含错误详情的 JSONRPCError
    """
    return JSONRPCError(
        MCPErrorCode.TOOL_EXECUTION_ERROR,
        f"Tool execution failed: {detail}",
        {"detail": detail},  # data 中包含详细错误信息
    )