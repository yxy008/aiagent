"""TDD 测试 - MCP 协议自研实现。

覆盖 spec S004（MCP 协议自研实现）中的核心契约：
- JSON-RPC 2.0 消息模型（Request/Response/Notification/Batch）
- 消息序列化/反序列化
- 错误码体系
- 消息类型自动判断

关联文档: doc/api_interaction.md 8.x
"""

import json

import pytest

from src.mcp.protocol.jsonrpc import (
    JSONRPCBatch,
    JSONRPCMessage,
    JSONRPCNotification,
    JSONRPCRequest,
    JSONRPCResponse,
)
from src.mcp.protocol.errors import (
    INTERNAL_ERROR,
    INVALID_REQUEST,
    JSONRPCError,
    MCPErrorCode,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
)


# ============================================================
# JSONRPCRequest 测试
# ============================================================

class TestJSONRPCRequest:
    """JSON-RPC 2.0 请求消息测试。

    契约（S004）：
    - 格式: {jsonrpc: "2.0", id, method, params}
    - create_response() 创建成功响应
    - create_error() 创建错误响应
    - is_notification() 判断是否为通知
    """

    def test_request_to_dict(self):
        """正向：请求序列化为字典。"""
        req = JSONRPCRequest(id=1, method="tools/list", params={})
        d = req.to_dict()
        assert d["jsonrpc"] == "2.0"
        assert d["id"] == 1
        assert d["method"] == "tools/list"
        assert d["params"] == {}

    def test_request_to_json(self):
        """正向：请求序列化为 JSON 字节串。"""
        req = JSONRPCRequest(id=1, method="tools/list", params={"key": "value"})
        data = req.to_json()
        assert isinstance(data, bytes)
        parsed = json.loads(data.decode("utf-8").strip())
        assert parsed["jsonrpc"] == "2.0"
        assert parsed["method"] == "tools/list"

    def test_request_with_string_id(self):
        """正向：字符串类型的 id。"""
        req = JSONRPCRequest(id="abc-123", method="initialize", params={})
        d = req.to_dict()
        assert d["id"] == "abc-123"

    def test_request_default_params(self):
        """正向：params 默认为空字典。"""
        req = JSONRPCRequest(id=1, method="test")
        assert req.params == {}

    def test_request_is_not_notification(self):
        """正向：有 id 的请求不是通知。"""
        req = JSONRPCRequest(id=1, method="test")
        assert req.is_notification() is False

    def test_request_create_response(self):
        """正向：为请求创建成功响应。"""
        req = JSONRPCRequest(id=1, method="tools/list")
        resp = req.create_response({"tools": []})
        assert resp.id == 1
        assert resp.result == {"tools": []}
        assert resp.is_success() is True

    def test_request_create_error(self):
        """正向：为请求创建错误响应。"""
        req = JSONRPCRequest(id=1, method="unknown")
        error = JSONRPCError(METHOD_NOT_FOUND.code, "Method not found", "unknown", METHOD_NOT_FOUND.message)
        resp = req.create_error(error)
        assert resp.id == 1
        assert resp.is_error() is True


# ============================================================
# JSONRPCResponse 测试
# ============================================================

class TestJSONRPCResponse:
    """JSON-RPC 2.0 响应消息测试。

    契约（S004）：
    - 成功响应: {jsonrpc: "2.0", id, result}
    - 错误响应: {jsonrpc: "2.0", id, error: {code, message, data, hint}}
    - result 和 error 互斥
    """

    def test_success_response_to_dict(self):
        """正向：成功响应序列化。"""
        resp = JSONRPCResponse(id=1, result={"status": "ok"})
        d = resp.to_dict()
        assert d["jsonrpc"] == "2.0"
        assert d["id"] == 1
        assert d["result"] == {"status": "ok"}
        assert "error" not in d

    def test_error_response_to_dict(self):
        """正向：错误响应序列化。"""
        error = JSONRPCError(-32600, "Invalid Request", None, "Invalid Request")
        resp = JSONRPCResponse(id=1, error=error)
        d = resp.to_dict()
        assert "error" in d
        assert "result" not in d
        assert d["error"]["code"] == -32600

    def test_is_success(self):
        """正向：无 error 时 is_success 返回 True。"""
        resp = JSONRPCResponse(id=1, result="ok")
        assert resp.is_success() is True
        assert resp.is_error() is False

    def test_is_error(self):
        """正向：有 error 时 is_error 返回 True。"""
        error = JSONRPCError(-32600, "Invalid", None, "Invalid")
        resp = JSONRPCResponse(id=1, error=error)
        assert resp.is_error() is True
        assert resp.is_success() is False

    def test_null_id_response(self):
        """边界：id 为 None 的响应（如 parse error）。"""
        error = JSONRPCError(-32700, "Parse error", None, "Parse error")
        resp = JSONRPCResponse(id=None, error=error)
        d = resp.to_dict()
        assert d["id"] is None


# ============================================================
# JSONRPCNotification 测试
# ============================================================

class TestJSONRPCNotification:
    """JSON-RPC 2.0 通知消息测试。

    契约（S004）：
    - 格式: {jsonrpc: "2.0", method, params}
    - 无 id 字段
    """

    def test_notification_to_dict(self):
        """正向：通知序列化（不含 id）。"""
        notif = JSONRPCNotification(method="notifications/initialized", params={})
        d = notif.to_dict()
        assert d["jsonrpc"] == "2.0"
        assert d["method"] == "notifications/initialized"
        assert "id" not in d

    def test_notification_to_json(self):
        """正向：通知序列化为 JSON 字节串。"""
        notif = JSONRPCNotification(method="notifications/cancelled", params={"reason": "timeout"})
        data = notif.to_json()
        parsed = json.loads(data.decode("utf-8").strip())
        assert "id" not in parsed
        assert parsed["method"] == "notifications/cancelled"

    def test_notification_default_params(self):
        """正向：params 默认为空字典。"""
        notif = JSONRPCNotification(method="test")
        assert notif.params == {}


# ============================================================
# JSONRPCBatch 测试
# ============================================================

class TestJSONRPCBatch:
    """JSON-RPC 2.0 批量消息测试。

    契约（S004）：
    - 格式: 数组形式的多个请求/通知/响应
    """

    def test_batch_to_dict(self):
        """正向：批量消息序列化为数组。"""
        batch = JSONRPCBatch([
            JSONRPCRequest(id=1, method="tools/list"),
            JSONRPCNotification(method="notifications/initialized"),
        ])
        d = batch.to_dict()
        assert isinstance(d, list)
        assert len(d) == 2
        assert "id" in d[0]
        assert "id" not in d[1]

    def test_batch_to_json(self):
        """正向：批量消息序列化为 JSON 数组。"""
        batch = JSONRPCBatch([
            JSONRPCRequest(id=1, method="method1"),
            JSONRPCRequest(id=2, method="method2"),
        ])
        data = batch.to_json()
        parsed = json.loads(data.decode("utf-8").strip())
        assert isinstance(parsed, list)
        assert len(parsed) == 2


# ============================================================
# JSONRPCMessage 解析测试
# ============================================================

class TestJSONRPCMessageParsing:
    """JSON-RPC 消息自动解析测试。

    契约（S004）：
    - from_json 自动判断消息类型
    - method + id -> Request
    - method only -> Notification
    - result -> Response（成功）
    - error -> Response（失败）
    - 数组 -> Batch
    """

    def test_parse_request(self):
        """正向：解析请求消息。"""
        raw = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode()
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCRequest)
        assert msg.id == 1
        assert msg.method == "tools/list"

    def test_parse_notification(self):
        """正向：解析通知消息（无 id）。"""
        raw = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}).encode()
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCNotification)
        assert msg.method == "notifications/initialized"

    def test_parse_success_response(self):
        """正向：解析成功响应。"""
        raw = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": []}}).encode()
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCResponse)
        assert msg.is_success() is True
        assert msg.result == {"tools": []}

    def test_parse_error_response(self):
        """正向：解析错误响应。"""
        raw = json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "error": {"code": -32601, "message": "Method not found", "data": None, "hint": "Method not found"},
        }).encode()
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCResponse)
        assert msg.is_error() is True

    def test_parse_batch(self):
        """正向：解析批量消息。"""
        raw = json.dumps([
            {"jsonrpc": "2.0", "id": 1, "method": "method1", "params": {}},
            {"jsonrpc": "2.0", "method": "notif", "params": {}},
        ]).encode()
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCBatch)
        assert len(msg.items) == 2

    def test_parse_empty_raises_error(self):
        """负向：空输入抛出 PARSE_ERROR。"""
        with pytest.raises(JSONRPCError) as exc_info:
            JSONRPCMessage.from_json(b"")
        assert exc_info.value.code == PARSE_ERROR.code

    def test_parse_invalid_json_raises_error(self):
        """负向：无效 JSON 抛出错误。"""
        with pytest.raises(JSONRPCError):
            JSONRPCMessage.from_json(b"not valid json{")

    def test_parse_unrecognized_format_raises_error(self):
        """负向：无法识别的消息格式抛出错误。"""
        with pytest.raises(JSONRPCError):
            JSONRPCMessage.from_json(json.dumps({"jsonrpc": "2.0", "id": 1}).encode())

    def test_parse_string_input(self):
        """正向：接受字符串输入。"""
        raw = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "test", "params": {}})
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCRequest)


# ============================================================
# JSONRPCError 测试
# ============================================================

class TestJSONRPCError:
    """JSON-RPC 错误码体系测试。

    契约（S004）：
    - 标准错误码: -32700(PARSE_ERROR), -32600(INVALID_REQUEST), -32601(METHOD_NOT_FOUND)
    - MCP 扩展错误码
    """

    def test_parse_error_code(self):
        """正向：PARSE_ERROR 错误码为 -32700。"""
        assert PARSE_ERROR.code == -32700

    def test_invalid_request_code(self):
        """正向：INVALID_REQUEST 错误码为 -32600。"""
        assert INVALID_REQUEST.code == -32600

    def test_method_not_found_code(self):
        """正向：METHOD_NOT_FOUND 错误码为 -32601。"""
        assert METHOD_NOT_FOUND.code == -32601

    def test_internal_error_code(self):
        """正向：INTERNAL_ERROR 错误码为 -32603。"""
        assert INTERNAL_ERROR.code == -32603

    def test_error_to_dict(self):
        """正向：错误对象序列化。"""
        error = JSONRPCError(-32600, "Invalid Request", "details", "hint")
        d = error.to_dict()
        assert d["code"] == -32600
        assert d["message"] == "Invalid Request"

    def test_error_from_dict(self):
        """正向：从字典反序列化错误。"""
        d = {"code": -32601, "message": "Method not found", "data": None, "hint": "Method not found"}
        error = JSONRPCError.from_dict(d)
        assert error.code == -32601
        assert error.message == "Method not found"


# ============================================================
# 序列化/反序列化往返测试
# ============================================================

class TestRoundTrip:
    """消息序列化/反序列化往返测试。"""

    def test_request_round_trip(self):
        """正向：请求序列化后反序列化得到相同结果。"""
        original = JSONRPCRequest(id=42, method="tools/call", params={"name": "weather"})
        data = original.to_json()
        parsed = JSONRPCMessage.from_json(data)
        assert isinstance(parsed, JSONRPCRequest)
        assert parsed.id == 42
        assert parsed.method == "tools/call"
        assert parsed.params == {"name": "weather"}

    def test_notification_round_trip(self):
        """正向：通知序列化后反序列化得到相同结果。"""
        original = JSONRPCNotification(method="notifications/initialized", params={})
        data = original.to_json()
        parsed = JSONRPCMessage.from_json(data)
        assert isinstance(parsed, JSONRPCNotification)
        assert parsed.method == "notifications/initialized"

    def test_response_round_trip(self):
        """正向：成功响应序列化后反序列化得到相同结果。"""
        original = JSONRPCResponse(id=1, result={"status": "ok"})
        data = original.to_json()
        parsed = JSONRPCMessage.from_json(data)
        assert isinstance(parsed, JSONRPCResponse)
        assert parsed.result == {"status": "ok"}
