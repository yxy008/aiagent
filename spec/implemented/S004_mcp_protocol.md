# S004 - MCP 协议自研实现

| 字段 | 值 |
|------|-----|
| 状态 | implemented |
| 分类 | design |
| 创建日期 | 2026-03-10 |
| 实现日期 | 2026-03-25 |

## 契约

### 行为契约

基于 JSON-RPC 2.0 从零实现 MCP 协议栈，零第三方 SDK 依赖：

1. **Server 端** — 暴露本地工具给外部 Agent
   - 支持 stdio / HTTP+SSE / WebSocket 三种传输
   - 工具/资源/提示词注册表
   - initialize 握手 + 能力协商

2. **Client 端** — 连接远程 MCP Server，发现并调用工具
   - 自动握手 + 工具发现
   - 重连机制（指数退避）
   - 健康检查

3. **工具桥接** — MCPToolDefinition 继承 ToolDefinition
   - Agent 完全不感知工具是本地还是远程
   - 远程工具加命名空间前缀避免冲突

### API 契约

```python
# Server 端
server = MCPServer(name="my-service", version="1.0.0")
server.register_tool(name, description, handler, input_schema)
await server.serve_stdio()       # stdio 模式
await server.serve_http(port)    # HTTP+SSE 模式
await server.serve_ws(port)      # WebSocket 模式

# Client 端
client = MCPClient(transport)
await client.connect()           # 握手 + 能力协商
tools = await client.list_tools()
result = await client.call_tool(name, arguments)

# 工具桥接
registered = await register_mcp_tools(client, tool_registry, namespace="crm")

# HTTP 端点
POST /eval/chat    {"input": str} -> {"output": str, "trace_id": str, "duration_ms": int}
GET  /eval/health  -> {"model": str, "provider": str, "tools_count": int}
```

**JSON-RPC 2.0 消息格式**：
- Request: `{"jsonrpc": "2.0", "method": str, "params": dict, "id": int}`
- Response: `{"jsonrpc": "2.0", "result": any, "id": int}`
- Error: `{"jsonrpc": "2.0", "error": {"code": int, "message": str}, "id": int}`

## 验收标准

- [x] JSON-RPC 2.0 消息模型正确（Request/Response/Notification/Batch）
- [x] Server 端工具注册和调用正确
- [x] Client 端连接、握手、发现、调用流程完整
- [x] stdio 传输正常工作
- [x] HTTP+SSE 传输正常工作
- [x] WebSocket 传输正常工作
- [x] MCPToolDefinition 正确桥接到 ToolRegistry
- [x] 预置 CRM 场景（5 个工具）可正常运行
- [x] 测试文件：tests/unit/test_mcp.py（39 tests 历史）+ test/test_mcp.py（TDD 验收测试）

## 实现锚点

| 文件 | 函数/类 | 说明 |
|------|---------|------|
| src/mcp/protocol/jsonrpc.py | JSONRPCRequest/Response | JSON-RPC 2.0 消息模型 |
| src/mcp/protocol/errors.py | MCPErrorCodes | 标准错误码 + MCP 扩展 |
| src/mcp/protocol/lifecycle.py | LifecycleHandler | initialize 握手 |
| src/mcp/server/server.py | MCPServer | Server 核心（消息路由） |
| src/mcp/server/registry.py | ServerRegistry | 工具/资源/提示词注册 |
| src/mcp/server/transports/stdio.py | StdioServerTransport | stdio 传输 |
| src/mcp/server/transports/http_sse.py | HTTPSSEServerTransport | HTTP+SSE 传输 |
| src/mcp/server/transports/websocket.py | WebSocketServerTransport | WebSocket 传输 |
| src/mcp/client/client.py | MCPClient | Client 核心 |
| src/mcp/client/transports/stdio.py | StdioClientTransport | 子进程 stdio |
| src/mcp/client/transports/http_sse.py | HTTPSSEClientTransport | HTTP 传输 |
| src/mcp/client/transports/websocket.py | WebSocketClientTransport | WebSocket 传输 |
| src/mcp/integration/tool_bridge.py | MCPToolDefinition | 远程->本地桥接 |
| src/mcp/integration/server_launcher.py | build_demo_scenario_server() | 预置 CRM 场景 |

## 兼容影响

- 影响范围：新增模块，不影响现有工具系统
- 迁移方案：不适用
- 向后兼容：是
