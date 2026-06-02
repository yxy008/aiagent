"""MCP integration tests — end-to-end JSON-RPC 2.0, server, client, and tool bridge.

Tests the full MCP flow:
1. JSON-RPC 2.0 message serialization/parsing
2. Server registry and handlers
3. Client handshake and tool discovery
4. MCPToolDefinition bridging remote tools into local ToolRegistry
5. Demo scenario: Customer Support Intelligence
"""

import json
import pytest

from src.mcp.protocol.jsonrpc import (
    JSONRPCRequest,
    JSONRPCResponse,
    JSONRPCNotification,
    JSONRPCMessage,
)
from src.mcp.protocol.errors import JSONRPCError, MCPErrorCode
from src.mcp.protocol.lifecycle import InitializeRequest, InitializeResult
from src.mcp.types import MCPTool, ToolResult, Capabilities, Implementation
from src.mcp.server.registry import ServerRegistry
from src.mcp.server.handlers.tools import ToolHandler
from src.mcp.server.handlers.lifecycle import LifecycleHandler
from src.mcp.integration.server_launcher import build_demo_scenario_server
from src.mcp.integration.tool_bridge import MCPToolDefinition


# ═══════════════════════════════════════════════════════════════
# JSON-RPC 2.0 Message Tests
# ═══════════════════════════════════════════════════════════════

class TestJSONRPCMessages:
    """JSON-RPC 2.0 message serialization and parsing."""

    def test_request_serialization(self):
        req = JSONRPCRequest(id=1, method="tools/list", params={})
        d = req.to_dict()
        assert d["jsonrpc"] == "2.0"
        assert d["id"] == 1
        assert d["method"] == "tools/list"

    def test_request_to_json(self):
        req = JSONRPCRequest(id=1, method="ping", params={})
        raw = req.to_json()
        assert b'"jsonrpc":"2.0"' in raw
        assert b'"method":"ping"' in raw

    def test_response_success(self):
        resp = JSONRPCResponse(id=1, result={"tools": []})
        d = resp.to_dict()
        assert d["result"] == {"tools": []}
        assert "error" not in d
        assert not resp.is_error()

    def test_response_error(self):
        err = JSONRPCError(MCPErrorCode.METHOD_NOT_FOUND, "Method not found")
        resp = JSONRPCResponse(id=1, error=err)
        assert resp.is_error()
        d = resp.to_dict()
        assert d["error"]["code"] == -32601

    def test_notification(self):
        notif = JSONRPCNotification(method="notifications/initialized")
        d = notif.to_dict()
        assert d["method"] == "notifications/initialized"
        assert "id" not in d

    def test_parse_request(self):
        raw = b'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}\n'
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCRequest)
        assert msg.method == "tools/list"

    def test_parse_response(self):
        raw = b'{"jsonrpc":"2.0","id":1,"result":{"tools":[]}}\n'
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCResponse)
        assert msg.result == {"tools": []}

    def test_parse_notification(self):
        raw = b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCNotification)

    def test_parse_error_response(self):
        raw = b'{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"Method not found"}}\n'
        msg = JSONRPCMessage.from_json(raw)
        assert isinstance(msg, JSONRPCResponse)
        assert msg.is_error()

    def test_parse_invalid_json(self):
        with pytest.raises(JSONRPCError):
            JSONRPCMessage.from_json(b'not json')

    def test_request_create_response(self):
        req = JSONRPCRequest(id=42, method="test")
        resp = req.create_response({"ok": True})
        assert resp.id == 42
        assert resp.result == {"ok": True}

    def test_request_create_error(self):
        req = JSONRPCRequest(id=42, method="test")
        err = JSONRPCError(-32000, "Tool not found")
        resp = req.create_error(err)
        assert resp.is_error()
        assert resp.error.code == -32000


# ═══════════════════════════════════════════════════════════════
# Lifecycle Tests
# ═══════════════════════════════════════════════════════════════

class TestLifecycle:
    """Initialize handshake and capability negotiation."""

    def test_initialize_request(self):
        req = InitializeRequest(
            protocol_version="2024-11-05",
            capabilities=Capabilities(tools=True),
            client_info=Implementation("test-client", "1.0.0"),
        )
        d = req.to_dict()
        assert d["protocolVersion"] == "2024-11-05"
        assert "tools" in d["capabilities"]
        assert d["clientInfo"]["name"] == "test-client"

    def test_initialize_result(self):
        result = InitializeResult(
            capabilities=Capabilities(tools=True, resources=True),
            server_info=Implementation("test-server", "2.0.0"),
        )
        d = result.to_dict()
        assert "tools" in d["capabilities"]
        assert "resources" in d["capabilities"]
        assert d["serverInfo"]["name"] == "test-server"

    def test_lifecycle_handler_initialize(self):
        handler = LifecycleHandler(
            server_info=Implementation("test-server"),
            capabilities=Capabilities(tools=True),
        )

        # Simulate initialize
        import asyncio
        result = asyncio.run(handler.handle("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1.0.0"},
        }))

        assert result["serverInfo"]["name"] == "test-server"

    def test_lifecycle_handler_ping(self):
        import asyncio
        handler = LifecycleHandler()
        result = asyncio.run(handler.handle("ping", {}))
        assert result == {}


# ═══════════════════════════════════════════════════════════════
# Server Registry Tests
# ═══════════════════════════════════════════════════════════════

class TestServerRegistry:
    """Server-side tool registry."""

    def test_register_and_list_tools(self):
        registry = ServerRegistry()
        tool = MCPTool(
            name="test_tool",
            description="A test tool",
            input_schema={"type": "object", "properties": {"x": {"type": "number"}}},
        )
        registry.register_tool(tool, lambda x: x * 2)
        tools = registry.list_tools()
        assert len(tools) == 1
        assert tools[0]["name"] == "test_tool"

    def test_call_tool_sync(self):
        import asyncio
        registry = ServerRegistry()
        tool = MCPTool(name="add", description="Add two numbers")
        registry.register_tool(tool, lambda a, b: a + b)
        result = asyncio.run(registry.call_tool("add", {"a": 3, "b": 4}))
        assert result.is_error is False
        text = result.content[0]["text"]
        assert "7" in text

    def test_call_tool_not_found(self):
        import asyncio
        registry = ServerRegistry()
        result = asyncio.run(registry.call_tool("nonexistent", {}))
        assert result.is_error
        assert "not found" in result.content[0]["text"].lower()

    def test_register_resource(self):
        registry = ServerRegistry()
        from src.mcp.types import Resource
        resource = Resource(uri="docs://readme", name="README", description="Project readme")
        registry.register_resource(resource, lambda: "# Hello")
        assert len(registry.list_resources()) == 1

    def test_read_resource(self):
        registry = ServerRegistry()
        from src.mcp.types import Resource
        resource = Resource(uri="docs://readme", name="README")
        registry.register_resource(resource, lambda: "# Hello World")
        content = registry.read_resource("docs://readme")
        assert content == "# Hello World"

    def test_read_resource_not_found(self):
        registry = ServerRegistry()
        assert registry.read_resource("docs://nonexistent") is None


# ═══════════════════════════════════════════════════════════════
# Tool Handler Tests
# ═══════════════════════════════════════════════════════════════

class TestToolHandler:
    """tools/list and tools/call handlers."""

    def test_tools_list(self):
        import asyncio
        registry = ServerRegistry()
        registry.register_tool(
            MCPTool(name="echo", description="Echo input"),
            lambda message: message,
        )
        handler = ToolHandler(registry)
        result = asyncio.run(handler.handle("tools/list", {}))
        assert len(result["tools"]) == 1

    def test_tools_call(self):
        import asyncio
        registry = ServerRegistry()
        registry.register_tool(
            MCPTool(name="greet", description="Greet someone"),
            lambda name: f"Hello, {name}!",
        )
        handler = ToolHandler(registry)
        result = asyncio.run(handler.handle("tools/call", {
            "name": "greet",
            "arguments": {"name": "World"},
        }))
        assert result["isError"] is False
        assert "Hello, World!" in result["content"][0]["text"]

    def test_tools_call_not_found(self):
        import asyncio
        registry = ServerRegistry()
        handler = ToolHandler(registry)
        with pytest.raises(JSONRPCError) as exc:
            asyncio.run(handler.handle("tools/call", {
                "name": "nonexistent",
                "arguments": {},
            }))
        assert exc.value.code == MCPErrorCode.TOOL_NOT_FOUND


# ═══════════════════════════════════════════════════════════════
# Demo Scenario: Customer Support Intelligence Server
# ═══════════════════════════════════════════════════════════════

class TestDemoScenario:
    """End-to-end test of the Customer Support Intelligence MCP server."""

    def test_server_builds(self):
        server = build_demo_scenario_server()
        tools = server.registry.list_tools()
        tool_names = {t["name"] for t in tools}
        assert "lookup_customer" in tool_names
        assert "lookup_order" in tool_names
        assert "lookup_product" in tool_names
        assert "sentiment_analyze" in tool_names
        assert "knowledge_search" in tool_names
        assert len(tools) == 5

    def test_lookup_customer_by_id(self):
        import asyncio
        server = build_demo_scenario_server()
        result = asyncio.run(server.registry.call_tool(
            "lookup_customer", {"customer_id": "C001"}
        ))
        assert not result.is_error
        text = result.content[0]["text"]
        data = json.loads(text) if text.startswith("{") else eval(text)
        assert data["found"] is True
        assert data["customer"]["name"] == "Acme Corp"

    def test_lookup_customer_not_found(self):
        import asyncio
        server = build_demo_scenario_server()
        result = asyncio.run(server.registry.call_tool(
            "lookup_customer", {"customer_id": "C999"}
        ))
        assert not result.is_error
        text = result.content[0]["text"]
        data = json.loads(text) if text.startswith("{") else eval(text)
        assert data["found"] is False

    def test_lookup_order_enriched(self):
        import asyncio
        server = build_demo_scenario_server()
        result = asyncio.run(server.registry.call_tool(
            "lookup_order", {"order_id": "ORD-1001"}
        ))
        assert not result.is_error
        text = result.content[0]["text"]
        data = json.loads(text) if text.startswith("{") else eval(text)
        assert data["found"] is True
        assert data["customer_name"] == "Acme Corp"
        assert "Enterprise Analytics Suite" in data["product_name"]

    def test_lookup_product(self):
        import asyncio
        server = build_demo_scenario_server()
        result = asyncio.run(server.registry.call_tool(
            "lookup_product", {"sku": "SKU-A100"}
        ))
        assert not result.is_error

    def test_sentiment_positive(self):
        import asyncio
        server = build_demo_scenario_server()
        result = asyncio.run(server.registry.call_tool(
            "sentiment_analyze", {"text": "Thank you so much, this is excellent and very helpful!"}
        ))
        assert not result.is_error
        text = result.content[0]["text"]
        data = json.loads(text) if text.startswith("{") else eval(text)
        assert data["sentiment"] == "positive"

    def test_sentiment_negative_urgent(self):
        import asyncio
        server = build_demo_scenario_server()
        result = asyncio.run(server.registry.call_tool(
            "sentiment_analyze", {"text": "This is broken and useless, I need help urgently!"}
        ))
        assert not result.is_error
        text = result.content[0]["text"]
        data = json.loads(text) if text.startswith("{") else eval(text)
        assert data["sentiment"] == "negative"
        assert data["urgent"] is True

    def test_knowledge_search(self):
        import asyncio
        server = build_demo_scenario_server()
        result = asyncio.run(server.registry.call_tool(
            "knowledge_search", {"query": "API"}
        ))
        assert not result.is_error
        text = result.content[0]["text"]
        data = json.loads(text) if text.startswith("{") else eval(text)
        assert data["total"] >= 1

    def test_knowledge_search_with_tag(self):
        import asyncio
        server = build_demo_scenario_server()
        result = asyncio.run(server.registry.call_tool(
            "knowledge_search", {"query": "data", "tag": "reporting"}
        ))
        assert not result.is_error


# ═══════════════════════════════════════════════════════════════
# MCPToolDefinition (Tool Bridge) Tests
# ═══════════════════════════════════════════════════════════════

class TestMCPToolDefinition:
    """Remote MCP tools bridged as local ToolDefinitions."""

    def test_bridge_from_mcp_tool(self):
        """Verify MCPToolDefinition correctly wraps an MCPTool."""
        remote_tool = MCPTool(
            name="calculator",
            description="Perform calculations",
            input_schema={
                "type": "object",
                "properties": {"expression": {"type": "string"}},
                "required": ["expression"],
            },
        )

        # We need a mock MCP client to create the bridge
        # For this test, we create a dummy client manually
        from src.mcp.client.client import MCPClient
        from src.mcp.client.transports.stdio import StdioClientTransport

        # Since we can't connect to a real server in unit tests,
        # we verify the ToolDefinition fields directly
        from unittest.mock import MagicMock
        mock_client = MagicMock(spec=MCPClient)
        mock_client.server_info = Implementation("test-server", "1.0.0")

        bridge = MCPToolDefinition(mock_client, remote_tool, namespace="test")

        assert bridge.name == "test_calculator"
        assert bridge.description == "Perform calculations"
        assert bridge.parameters == remote_tool.input_schema
        assert bridge.metadata["category"] == "mcp_remote"
        assert bridge.metadata["remote_server"] == "test-server"
        assert bridge.metadata["remote_tool_name"] == "calculator"
        assert bridge.remote_tool_name == "calculator"

    def test_bridge_without_namespace(self):
        remote_tool = MCPTool(name="search", description="Web search")
        from unittest.mock import MagicMock
        from src.mcp.client.client import MCPClient

        mock_client = MagicMock(spec=MCPClient)
        mock_client.server_info = None

        bridge = MCPToolDefinition(mock_client, remote_tool)

        assert bridge.name == "mcp_search"
        assert bridge.description == "Web search"


# ═══════════════════════════════════════════════════════════════
# Integration: Full MCP Flow (no real subprocess)
# ═══════════════════════════════════════════════════════════════

class TestMCPFullFlow:
    """End-to-end MCP flow — server + client without real transport."""

    def test_server_lifecycle_flow(self):
        """Simulate: connect → initialize → list tools → call tool."""
        import asyncio

        server = build_demo_scenario_server()
        handler = LifecycleHandler(
            server_info=Implementation("crm-server", "1.0.0"),
            capabilities=Capabilities(tools=True),
        )

        # 1. Initialize
        init_result = asyncio.run(handler.handle("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "agent", "version": "1.0.0"},
        }))
        assert init_result["serverInfo"]["name"] == "crm-server"
        assert "tools" in init_result["capabilities"]

        # 2. Initialized notification
        asyncio.run(handler.handle("notifications/initialized", {}))
        assert handler.is_initialized

        # 3. List tools
        tool_handler = ToolHandler(server.registry)
        tools_result = asyncio.run(tool_handler.handle("tools/list", {}))
        assert len(tools_result["tools"]) == 5

        # 4. Call a tool
        call_result = asyncio.run(tool_handler.handle("tools/call", {
            "name": "lookup_customer",
            "arguments": {"customer_id": "C001"},
        }))
        assert call_result["isError"] is False
        assert "Acme Corp" in str(call_result["content"])

    def test_error_propagation(self):
        """Verify errors propagate correctly through the JSON-RPC layer."""
        import asyncio

        server = build_demo_scenario_server()
        tool_handler = ToolHandler(server.registry)

        # Call a non-existent tool
        with pytest.raises(JSONRPCError) as exc:
            asyncio.run(tool_handler.handle("tools/call", {
                "name": "ghost_tool",
                "arguments": {},
            }))
        assert exc.value.code == MCPErrorCode.TOOL_NOT_FOUND

    def test_missing_required_params(self):
        """Verify parameter validation."""
        import asyncio

        server = build_demo_scenario_server()
        tool_handler = ToolHandler(server.registry)

        with pytest.raises(JSONRPCError) as exc:
            asyncio.run(tool_handler.handle("tools/call", {
                # Missing "name" parameter
                "arguments": {},
            }))
        assert exc.value.code == MCPErrorCode.INVALID_PARAMS
