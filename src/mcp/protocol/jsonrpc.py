"""JSON-RPC 2.0 消息模型 — 完全传输无关的消息格式层。

本文件是 MCP 协议栈的底层消息序列化/反序列化层，实现了 JSON-RPC 2.0 规范：
- Spec: https://www.jsonrpc.org/specification

消息类型：
  - Request（请求）:   {jsonrpc, id, method, params}  —— 有 id，期待响应
  - Response（响应）:  {jsonrpc, id, result} 或 {jsonrpc, id, error}
  - Notification（通知）: {jsonrpc, method, params} —— 无 id，不期待响应
  - Batch（批量）:     数组形式的多个请求/通知（JSON-RPC 2.0 §6）

在 MCP 协议栈中的角色：
  - 上层（Server/Client handler）使用 Request/Response/Notification 对象
  - 传输层（Transport）负责实际的字节流收发
  - 本层负责 JSON 序列化/反序列化，不关心传输方式

解析策略（_parse_single）：
  根据 JSON 中是否存在 {method, id, result, error} 来判断消息类型：
  - method + id → Request
  - 只有 method → Notification
  - 有 result → Response（成功）
  - 有 error → Response（失败）
"""

from __future__ import annotations

import json
from typing import Any

from src.mcp.protocol.errors import (
    JSONRPCError,
    MCPErrorCode,
    INTERNAL_ERROR,
    INVALID_REQUEST,
    PARSE_ERROR,
    METHOD_NOT_FOUND,
)


class JSONRPCMessage:
    """所有 JSON-RPC 2.0 消息的共享序列化逻辑。

    提供了 to_json/from_json 静态方法，使得其他消息类（Request、Response、Notification）
    可以复用序列化逻辑。
    """

    def to_json(self) -> bytes:
        """将消息序列化为 JSON 字节串（每行一条完整消息，以换行符结尾）。

        这是 MCP 行协议的标准格式：一行一条 JSON-RPC 消息。

        Returns:
            UTF-8 编码的 JSON 字节串 + 换行符
        """
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"

    @staticmethod
    def from_json(data: bytes | str) -> JSONRPCRequest | JSONRPCResponse | JSONRPCNotification | JSONRPCBatch:
        """解析原始 JSON 行，自动判断消息类型并返回对应类型实例。

        支持两种输入格式：
        - bytes: 从底层 I/O 读取的原始字节
        - str: 文本形式的 JSON

        解析逻辑：
          1. 先判断是否为数组 → Batch（批量消息）
          2. 否则 → 调用 _parse_single 解析单条消息

        Args:
            data: 原始 JSON 数据（bytes 或 str）

        Returns:
            对应类型的 JSON-RPC 消息对象

        Raises:
            PARSE_ERROR: 输入为空时
            JSONRPCError: JSON 解析失败时
        """
        if isinstance(data, bytes):
            text = data.decode("utf-8").strip()  # bytes → str，去除首尾空白
        else:
            text = data.strip()

        if not text:  # 空输入，无法解析
            raise PARSE_ERROR

        try:
            raw = json.loads(text)
        except json.JSONDecodeError as e:  # JSON 格式不合法
            raise JSONRPCError(PARSE_ERROR.code, f"Parse error: {e}", str(e), PARSE_ERROR.message)

        # Batch — 数组形式，包含多条请求/通知（JSON-RPC 2.0 §6）
        if isinstance(raw, list):
            items = [JSONRPCMessage._parse_single(item) for item in raw]
            return JSONRPCBatch(items)

        # 单条消息
        return JSONRPCMessage._parse_single(raw)

    @staticmethod
    def _parse_single(raw: dict[str, Any]) -> JSONRPCRequest | JSONRPCResponse | JSONRPCNotification:
        """解析单条 JSON-RPC 消息字典，根据字段判断消息类型。

        判断优先级（按 JSON-RPC 2.0 规范）：
          1. 有 method + id → 这是 Request（RPC 调用）
          2. 只有 method → 这是 Notification（单向通知，无 id）
          3. 有 result → 这是 Response（成功响应）
          4. 有 error → 这是 Response（错误响应）
          5. 都不满足 → 抛出 PARSE_ERROR（无法识别的消息格式）

        Args:
            raw: 已解析的 JSON 字典

        Returns:
            对应类型的 JSON-RPC 消息对象

        Raises:
            JSONRPCError: 消息格式无法识别时
        """
        if "method" in raw and "id" in raw:  # 有方法名 + 有 id = 请求
            return JSONRPCRequest(
                id=raw["id"],
                method=raw["method"],
                params=raw.get("params", {}),
            )
        elif "method" in raw:  # 有方法名但没有 id = 通知
            return JSONRPCNotification(
                method=raw["method"],
                params=raw.get("params", {}),
            )
        elif "result" in raw:  # 有 result 字段 = 成功响应
            return JSONRPCResponse(
                id=raw["id"],
                result=raw["result"],
            )
        elif "error" in raw:  # 有 error 字段 = 错误响应
            return JSONRPCResponse(
                id=raw.get("id"),  # id 可能为 null（如 parse error 响应）
                error=JSONRPCError.from_dict(raw["error"]),
            )
        else:
            # 以上条件都不满足，无法确定消息类型
            raise JSONRPCError(PARSE_ERROR.code, "Invalid JSON-RPC message", str(raw), PARSE_ERROR.message)


class JSONRPCRequest:
    """JSON-RPC 2.0 请求 — 一个从客户端到服务器（或服务器到客户端）的 RPC 调用。

    包含：
    - jsonrpc: 协议版本，固定为 "2.0"
    - id: 请求标识（数字或字符串），用于匹配响应
    - method: 调用的方法名（如 "tools/list"）
    - params: 方法参数（字典格式）

    提供便捷方法：
    - create_response(): 为当前请求创建成功响应
    - create_error(): 为当前请求创建错误响应
    - is_notification(): 判断是否为通知（无 id 的请求）
    """

    def __init__(self, id: int | str, method: str, params: dict[str, Any] | None = None):
        """初始化 JSON-RPC 请求。

        Args:
            id: 请求标识符，用于将响应与请求关联
            method: 要调用的方法名
            params: 方法参数（可选，默认为空字典）
        """
        self.jsonrpc = "2.0"  # 协议版本，固定 2.0
        self.id = id
        self.method = method
        self.params = params or {}  # 确保不为 None

    def to_dict(self) -> dict[str, Any]:
        """序列化为 JSON-RPC 请求字典。

        Returns:
            包含 jsonrpc、id、method、params 的字典
        """
        return {
            "jsonrpc": self.jsonrpc,
            "id": self.id,
            "method": self.method,
            "params": self.params,
        }

    def to_json(self) -> bytes:
        """序列化为 JSON 字节串（委托给 JSONRPCMessage.to_json）。"""
        return JSONRPCMessage.to_json(self)

    def is_notification(self) -> bool:
        """通知是没有 id 的请求 — 服务器不应回复。

        Returns:
            如果 id 为 None 则返回 True
        """
        return self.id is None

    def create_response(self, result: Any) -> "JSONRPCResponse":
        """为当前请求创建一个成功响应。

        Args:
            result: 响应结果数据

        Returns:
            携带相同 id 的 JSONRPCResponse
        """
        return JSONRPCResponse(id=self.id, result=result)

    def create_error(self, error: JSONRPCError) -> "JSONRPCResponse":
        """为当前请求创建一个错误响应。

        Args:
            error: JSON-RPC 错误对象

        Returns:
            携带相同 id 和错误信息的 JSONRPCResponse
        """
        return JSONRPCResponse(id=self.id, error=error)


class JSONRPCResponse:
    """JSON-RPC 2.0 响应 — 对某个请求的成功或错误回复。

    如果携带 error 则为错误响应（is_error() 返回 True），
    如果携带 result 则为成功响应（is_success() 返回 True）。

    注意：result 和 error 是互斥的 —— MCP 遵循 JSON-RPC 2.0 规范：
    成功时 error 为 None，失败时 result 为 None。
    """

    def __init__(
        self,
        id: int | str | None,  # 对应请求的 id，如果无法解析请求则为 None
        result: Any = None,  # 成功结果（与 error 互斥）
        error: JSONRPCError | None = None,  # 错误信息（与 result 互斥）
    ):
        self.jsonrpc = "2.0"  # 协议版本，固定 2.0
        self.id = id
        self.result = result
        self.error = error

    def to_dict(self) -> dict[str, Any]:
        """序列化为 JSON-RPC 响应字典。

        根据错误状态输出 result 或 error 字段（JSON-RPC 2.0 要求两者不同时出现）。

        Returns:
            包含 jsonrpc、id 及 result 或 error 的字典
        """
        d: dict[str, Any] = {"jsonrpc": self.jsonrpc, "id": self.id}
        if self.error:  # 错误响应 → 输出 error 字段
            d["error"] = self.error.to_dict()
        else:  # 成功响应 → 输出 result 字段
            d["result"] = self.result
        return d

    def to_json(self) -> bytes:
        """序列化为 JSON 字节串（委托给 JSONRPCMessage.to_json）。"""
        return JSONRPCMessage.to_json(self)

    def is_error(self) -> bool:
        """判断是否为错误响应。

        Returns:
            error 不为 None 时返回 True
        """
        return self.error is not None

    def is_success(self) -> bool:
        """判断是否为成功响应。

        Returns:
            error 为 None 时返回 True
        """
        return self.error is None


class JSONRPCNotification:
    """JSON-RPC 2.0 单向通知 — 发送方不期待任何响应。

    通知没有 id 字段，接收方收到后处理但不回复。
    在 MCP 中用于 initialized 通知和 cancelled 通知等场景。
    """

    def __init__(self, method: str, params: dict[str, Any] | None = None):
        """初始化 JSON-RPC 通知。

        Args:
            method: 通知方法名（如 "notifications/initialized"）
            params: 通知参数（可选）
        """
        self.jsonrpc = "2.0"  # 协议版本
        self.method = method
        self.params = params or {}  # 确保不为 None

    def to_dict(self) -> dict[str, Any]:
        """序列化为 JSON-RPC 通知字典（不含 id 字段）。

        Returns:
            包含 jsonrpc、method、params 的字典
        """
        return {
            "jsonrpc": self.jsonrpc,
            "method": self.method,
            "params": self.params,
        }

    def to_json(self) -> bytes:
        """序列化为 JSON 字节串（委托给 JSONRPCMessage.to_json）。"""
        return JSONRPCMessage.to_json(self)


class JSONRPCBatch:
    """JSON-RPC 2.0 批量消息 — 包含多条请求/通知/响应的数组（§6）。

    客户端可以发送批量请求，服务器可以返回批量响应。
    批量中的每一项可以是 Request、Response 或 Notification。
    """

    def __init__(self, items: list[JSONRPCRequest | JSONRPCResponse | JSONRPCNotification]):
        """初始化批量消息。

        Args:
            items: 消息列表，每项为 Request、Response 或 Notification
        """
        self.items = items

    def to_dict(self) -> list[dict[str, Any]]:
        """序列化为 JSON 数组（每个元素为对应消息的字典形式）。

        Returns:
            消息字典列表
        """
        return [item.to_dict() for item in self.items]

    def to_json(self) -> bytes:
        """序列化为 JSON 字节串（批量消息不需要 JSONRPCMessage.to_json 委托）。

        Returns:
            JSON 数组的 UTF-8 字节串 + 换行符
        """
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"