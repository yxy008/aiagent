# Enterprise AI Agent

企业级多工具 AI Agent，基于纯代码 ReAct 推理循环（Think → Act → Observe），支持联网搜索、数学计算、天气查询、股票查询、浏览器自动化。同时支持 OpenAI 和 Anthropic 双 LLM 服务商，通过 FastAPI 提供 RESTful + SSE 流式 + WebSocket 三种接口。

**v2.0 新增：** 多 Agent 协作系统（Supervisor → Specialist DAG 图）、自研 MCP 协议（JSON-RPC 2.0 从零实现）、可插拔基础设施（Redis / Milvus / PostgreSQL）、RLHF 人类反馈强化学习、多模态支持（Vision + TTS + ASR）。

---

## 项目架构

```
user ──> FastAPI / CLI
            │
   ┌────────┴────────────────────┐
   │        Agent Runtime        │  单 Agent 装配 + 会话管理
   │   + OrchestratorEngine      │  多 Agent 编排
   │   + MCPClient (工具桥接)     │  远程 MCP 工具接入
   └────────┬────────────────────┘
            │
   ┌────────┴────────┐
   │   ReAct Loop    │  Think → Act → Observe (纯代码 while 循环)
   └───┬─────────┬───┘
       │         │
  ┌────┴──┐  ┌───┴──────────┐
  │ LLM   │  │ Tool Registry │
  │ OpenAI│  │ web_search    │──── 远程工具 via MCPToolDefinition
  │Anthrpc│  │ calculator    │
  └───────┘  │ weather       │
             │ stocks        │
             │ browser       │
             └───────────────┘

Multi-Agent (OrchestratorEngine):
  SupervisorAgent (LLM 拆解任务) → TaskGraph (DAG)
      │                │                │
  Level 0 (并行):  ResearchAgent   ResearchAgent
      │                │                │
  Level 1 (依赖):     DataAgent ────────┘
      │
  SupervisorAgent.synthesize() → 最终回答

MCP (Model Context Protocol):
  MCPServer (自研 JSON-RPC 2.0) ←── stdio/http/ws ──→ MCPClient
       │                                                   │
  ServerRegistry (tools)                          MCPToolDefinition
       │                                          (ToolDefinition 子类)
  lookup_customer,                                   │
  lookup_order,                                 ToolRegistry
  knowledge_search...                           (Agent 无感知)
```

### 为什么不用 LangChain / LangGraph？

ReAct 循环本质上是一个简单的 `while` 循环，只有 3 个分支（回答、调用工具、出错）。纯代码实现零框架依赖、调试直观、无供应商锁定。所有企业特性（可观测性、安全护栏、沙箱）与循环框架正交，无论用不用 LangGraph 都需要自己实现。

同样，多 Agent DAG 执行引擎只有拓扑排序 + `asyncio.gather` 两个核心概念，~200 行代码完全可控。JSON-RPC 2.0 协议从零实现仅需 ~150 行，无任何第三方 MCP SDK 依赖。

---

## 功能特性

### 5 个内置工具

| 工具 | 功能 | 后端 | 并行 |
|---|---|---|---|
| `web_search` | 联网搜索 | Tavily / Brave | 是 |
| `calculator` | 数学表达式求值 | 沙箱化 Python eval | 是 |
| `weather` | 天气查询 + 预报 | OpenWeatherMap | 是 |
| `stocks` | 股票行情 + 公司信息 | Alpha Vantage | 是 |
| `browser` | 浏览器自动化 | Playwright + Chromium | 否 |

### 企业特性

- **ReAct 推理循环** — Think → Act → Observe，含最大迭代/超时/重复检测
- **双 LLM 服务商** — OpenAI (GPT-4o) + Anthropic (Claude)，统一抽象层，一键切换
- **工具路由** — LLM function calling 为主，意图匹配为回退
- **并行工具执行** — 无依赖工具通过 `asyncio.gather` 并发执行
- **SSE 流式传输** — 实时推送 think_start / tool_call / tool_result / done 事件
- **WebSocket** — 双向通信，支持浏览器 Agent 场景下的人工介入
- **安全护栏** — 提示注入检测、PII 扫描/脱敏、关键词阻止、毒性检测、提示泄露检测
- **可观测性** — 结构化 JSON 日志 + Prometheus 指标 + OpenTelemetry 链路追踪 + 审计事件
- **成本追踪** — 按模型定价计算每会话 Token 消耗
- **速率限制** — 令牌桶算法，支持按 IP 限流
- **会话管理** — 多轮对话，短期记忆 + 长期记忆（向量检索）
- **沙箱执行** — 按风险等级分层（inline / 进程 / Docker）
- **A/B 测试** — 提示词变体按会话分流

### v2.0 新增

- **多 Agent 协作** — Supervisor 规划 Agent 将复杂目标分解为 Task DAG，TaskGraphEngine 按拓扑层级并行执行，Specialist Agent 各司其职
- **自研 MCP 协议** — JSON-RPC 2.0 从零实现，MCP Server + Client，stdio/HTTP+SSE/WebSocket 三种传输，MCPToolDefinition 将远程工具无缝接入本地 ToolRegistry
- **可插拔基础设施** — ABC 抽象 + 配置切换：Redis（会话持久化）、Milvus/ChromaDB（向量存储）、PostgreSQL（审计存储）
- **OAuth2/OIDC 企业 SSO** — 3 种 Provider（OIDC / Google / GitHub），JWT HS256 令牌，AuthMiddleware 注入 + 角色权限控制
- **AgentScope 评测对接** — 协议适配层 + SDK Trace Reporter，零侵入接入已有评测平台
- **React 前端** — TypeScript + Ant Design 5 + Zustand 5，企业级 Chat UI + Admin Dashboard + Settings

---

## 环境要求

- Python **3.12+**
- （可选）Redis — 生产环境会话持久化
- （可选）Docker — 浏览器工具沙箱执行
- （可选）Milvus / ChromaDB — 长期记忆向量检索
- （可选）PostgreSQL — 审计事件持久化

## 安装

```bash
# 1. 克隆项目
cd D:\aiagent\aiagent

# 2. 创建虚拟环境
python -m venv .venv
source .venv/Scripts/activate   # Windows Git Bash
# 或 .venv\Scripts\activate     # Windows CMD

# 3. 安装核心依赖
pip install -e ".[dev]"

# 4.（可选）安装全部依赖（含 Milvus、Playwright 等）
pip install -e ".[dev,all]"
playwright install chromium
```

---

## 配置

### 方式一：环境变量（推荐快速开始）

复制 `.env.example` 为 `.env`，填入你的 API Key：

```bash
cp .env.example .env
```

```ini
# 必填：至少配置一个 LLM 服务商
OPENAI_API_KEY=sk-...
# 或
ANTHROPIC_API_KEY=sk-ant-...

# 选填：对应工具的 API Key
TAVILY_API_KEY=tvly-...        # 网络搜索（推荐）
BRAVE_API_KEY=BSA...           # 网络搜索（备选）
OPENWEATHERMAP_API_KEY=...     # 天气查询
ALPHA_VANTAGE_API_KEY=...      # 股票查询

# 选填：基础设施后端
REDIS_URL=redis://localhost:6379/0
MILVUS_HOST=localhost
MILVUS_PORT=19530
POSTGRES_AUDIT_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/aiagent

# 选填：OAuth2/OIDC SSO
AIAGENT_JWT_SECRET=your-random-secret-at-least-32-chars
# OIDC (Azure AD / Keycloak / Auth0)
OIDC_CLIENT_ID=your-client-id
OIDC_CLIENT_SECRET=your-client-secret
OIDC_DISCOVERY_URL=https://login.microsoftonline.com/{tenant}/v2.0
# Google OAuth2
GOOGLE_CLIENT_ID=your-client-id
GOOGLE_CLIENT_SECRET=your-client-secret
# GitHub OAuth2
GITHUB_CLIENT_ID=your-client-id
GITHUB_CLIENT_SECRET=your-client-secret

# 选填：AgentScope 评测上报
EVAL_AGENTSCOPE_API_KEY=your-api-key
EVAL_AGENTSCOPE_PROJECT_ID=your-project-id
```

### 方式二：YAML 配置文件

编辑 `config/development.yaml`，覆盖 `config/default.yaml` 中的默认值：

```yaml
# config/development.yaml
llm:
  provider: openai              # openai | anthropic | azure | ollama
  model: gpt-4o-mini           # 开发时用便宜模型
  temperature: 0.1
  max_tokens: 4096

agent:
  max_iterations: 10            # 最大推理迭代次数
  loop_timeout_seconds: 120     # 超时时间（秒）

tools:
  web_search:
    enabled: true
    provider: tavily
  calculator:
    enabled: true
  weather:
    enabled: false              # 设为 true 启用天气工具
  stocks:
    enabled: false              # 设为 true 启用股票工具
  browser:
    enabled: false              # 需要先安装 playwright

# ── v2.0 新增 ──

# 多 Agent 协作
multi_agent:
  enabled: false                # 设为 true 启用多 Agent 模式
  max_graph_depth: 3
  total_timeout_seconds: 300
  per_task_timeout_seconds: 60
  max_retries_per_task: 2
  collaboration:
    default_strategy: parallel_fan_out

# MCP 协议
mcp:
  # 作为 MCP Server 暴露工具给外部
  server:
    enabled: false
    transport: stdio            # stdio | http_sse | websocket
    http_port: 9000
    expose_tools: true

  # 作为 MCP Client 连接远程 MCP Server
  clients:
    - name: "external_crm"
      enabled: false
      transport: stdio          # stdio | http_sse | websocket
      command: "python"
      args: ["-m", "src.mcp.integration.server_launcher", "--transport", "stdio"]
      reconnect:
        enabled: true
        max_retries: 5
        backoff_seconds: 2
      health_check:
        enabled: true
        interval_seconds: 30
      tool_namespace: "crm"     # 远程工具加 crm_ 前缀

# 可插拔基础设施
memory:
  short_term:
    store: memory               # memory | redis
    redis_url: "redis://localhost:6379/0"
    session_ttl_seconds: 3600

  long_term:
    enabled: false
    store: memory               # memory | chromadb | milvus
    embedding_model: text-embedding-3-small
    milvus_host: "localhost"
    milvus_port: 19530
    milvus_collection: "aiagent_memories"
    milvus_dimension: 1536

observability:
  audit:
    store: file                 # file | postgres
    postgres_url: "postgresql+asyncpg://postgres:postgres@localhost:5432/aiagent"
    audit_table: "audit_events"
```

### 配置优先级

```
环境变量 (AIAGENT_*) > YAML 环境文件 > default.yaml
```

环境变量映射规则：`AIAGENT_LLM_PROVIDER` → `config["llm"]["provider"]`

### 各工具所需 API Key

| 工具 | 环境变量 | 获取地址 |
|---|---|---|
| LLM (OpenAI) | `OPENAI_API_KEY` | https://platform.openai.com |
| LLM (Anthropic) | `ANTHROPIC_API_KEY` | https://console.anthropic.com |
| 网络搜索 | `TAVILY_API_KEY` | https://tavily.com （免费额度 1000 次/月） |
| 网络搜索（备选） | `BRAVE_API_KEY` | https://brave.com/search/api |
| 天气 | `OPENWEATHERMAP_API_KEY` | https://openweathermap.org/api （免费） |
| 股票 | `ALPHA_VANTAGE_API_KEY` | https://www.alphavantage.co （免费 25 次/天） |

---

### 使用第三方 OpenAI 代理

如果你使用的是第三方代理服务（如 OpenRouter、DeepSeek、OneAPI、本地 LLM 代理等），只需设置 `OPENAI_BASE_URL` 指向代理地址，`OPENAI_API_KEY` 填写代理方提供的 Key：

```bash
# .env 中配置
OPENAI_API_KEY=你的第三方代理Key
OPENAI_BASE_URL=https://your-proxy.com/v1
LLM_PROVIDER=openai
LLM_MODEL=deepseek-v3    # 或者 gpt-4o / claude-3-opus 等代理支持的模型名
```

或在 `config/development.yaml` 中：

```yaml
llm:
  provider: openai
  model: deepseek-v3       # 代理支持的模型名

llm_providers:
  openai:
    base_url: https://your-proxy.com/v1
    api_key_env: OPENAI_API_KEY
```

**常用代理配置示例：**

| 代理服务 | `OPENAI_BASE_URL` | `LLM_MODEL` 示例 |
|---|---|---|
| DeepSeek 官方 | `https://api.deepseek.com/v1` | `deepseek-chat` |
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/gpt-4o` |
| 硅基流动 SiliconFlow | `https://api.siliconflow.cn/v1` | `deepseek-ai/DeepSeek-V3` |
| 本地 Ollama | `http://localhost:11434/v1` | `llama3.2` |
| 通用 OneAPI / New API | `https://your-host/v1` | 任意代理支持的模型 |

**Anthropic 代理同理：**

```bash
ANTHROPIC_API_KEY=你的Key
ANTHROPIC_BASE_URL=https://your-anthropic-proxy.com
```

> **注意**：`OPENAI_BASE_URL` 环境变量的优先级高于 `config/development.yaml` 中的配置。

---

## 启动方式

### 1. CLI 交互模式

```bash
python -m src.agent.cli
```

```
============================================================
  Enterprise AI Agent — Interactive Mode
  Model: gpt-4o-mini
  Tools: calculator, web_search
  Type 'exit' or 'quit' to stop.
  Type '/tools' to see available tools.
  Type '/new' to start a new session.
============================================================

You: What's sqrt(144) + 2**10?
Agent: sqrt(144) = 12, and 2**10 = 1024, so 12 + 1024 = 1036.

You: Search for the latest news about AI agents
Agent: [调用 web_search 工具...]
...
```

### 2. CLI 单次查询

```bash
python -m src.agent.cli "20 degrees Celsius in Fahrenheit"
```

### 3. HTTP API 服务

```bash
# 启动服务
uvicorn src.api.app:create_app --factory --host 0.0.0.0 --port 8000 --reload

# 或使用 Makefile
make serve
```

启动后访问：
- API 文档：http://localhost:8000/docs
- ReDoc：http://localhost:8000/redoc
- 健康检查：http://localhost:8000/admin/health

### 4. 开发模式（启用所有调试）

```bash
AIAGENT_ENV=development uvicorn src.api.app:create_app --factory --reload
```

### 5. 启动 MCP Server（自研协议，暴露工具给外部）

```bash
# stdio 模式（Claude Desktop 等 MCP 客户端可直接连接）
python -m src.mcp.integration.server_launcher --transport stdio

# HTTP + SSE 模式（远程 Agent 可通过 HTTP 连接）
python -m src.mcp.integration.server_launcher --transport http --port 9000

# WebSocket 模式（全双工实时通信）
python -m src.mcp.integration.server_launcher --transport ws --port 9001
```

MCP Server 启动后，任何兼容 MCP 的客户端（Claude Desktop、其他 AI Agent）都能发现并调用你暴露的工具。预置场景：**Customer Support Intelligence**（5 个 CRM 工具：客户查找、订单查询、产品信息、情感分析、知识库搜索）。

---

## API 接口

### 非流式聊天

```bash
curl -X POST http://localhost:8000/agent/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What is the weather in Tokyo and Sony stock price?",
    "session_id": null
  }'
```

响应：
```json
{
  "session_id": "a1b2c3d4-...",
  "response": "Currently in Tokyo it's 22.5°C, partly cloudy...",
  "iterations": 2,
  "tool_calls": [
    {"tool": "weather", "arguments": {"location": "Tokyo"}},
    {"tool": "stocks", "arguments": {"symbol": "SONY"}}
  ],
  "tokens": {"total_input_tokens": 1200, "total_output_tokens": 80},
  "errors": []
}
```

### SSE 流式聊天

```bash
curl -X POST http://localhost:8000/agent/chat/stream \
  -H "Content-Type: application/json" \
  -d '{"message": "Search for Python 3.13 release notes", "stream": true}' \
  --no-buffer
```

SSE 事件流：
```
event: start
data: {"session_id": "...", "message": "..."}

event: think_start
data: {"iteration": 0}

event: tool_call
data: {"name": "web_search", "arguments": {"query": "Python 3.13 release notes"}}

event: tool_result
data: {"name": "web_search", "status": "success", "summary": "..."}

event: done
data: {"response": "Python 3.13 was released on...", "iterations": 1}
```

### 多 Agent 协作接口（v2.0 新增）

```bash
# 复杂目标自动拆解为 DAG，多 Specialist 并行执行
curl -X POST http://localhost:8000/agent/multi-agent/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Should CloudMetrics enter the Southeast Asian SaaS market? Analyze competitors, regulations, and revenue potential."
  }'
```

执行流程：
1. **SupervisorAgent** 将目标拆解为 TaskGraph（9 个子任务）
2. **TaskGraphEngine** 按拓扑层级执行 — Level 0 的 5 个研究任务并行执行
3. **ResearchAgent** 搜索市场数据、竞品信息、法规要求
4. **DataAgent** 计算 TAM/SAM/SOM、分析竞争格局
5. **SupervisorAgent** 综合所有结果生成最终建议报告

响应：
```json
{
  "session_id": "a1b2c3d4-...",
  "response": "# Market Entry Analysis for CloudMetrics...\n\n## Executive Summary...",
  "task_graph": {
    "goal": "Should CloudMetrics enter the SE Asian SaaS market?",
    "tasks": [
      {"id": "t1", "description": "Research SaaS market size in SE Asia", "assigned_agent": "research"},
      {"id": "t2", "description": "Research competitors in Singapore", "assigned_agent": "research"},
      ...
    ]
  },
  "metrics": {
    "total_tasks": 9,
    "completed_tasks": 9,
    "failed_tasks": 0,
    "plan_duration_ms": 1200,
    "execution_duration_ms": 8500,
    "synthesis_duration_ms": 2500,
    "total_duration_ms": 12200
  }
}
```

### 其他接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/tools` | 列出所有可用工具（含 MCP 远程工具） |
| GET | `/sessions` | 列出所有会话 |
| GET | `/sessions/{id}` | 获取会话详情（含完整历史） |
| DELETE | `/sessions/{id}` | 删除会话 |
| GET | `/admin/health` | 健康检查 |
| GET | `/admin/config` | 查看配置（敏感信息已脱敏） |
| WS | `/ws/{session_id}` | WebSocket 双向通信 |
| POST | `/agent/multi-agent/chat` | **v2.0** 多 Agent 协作 |
| GET | `/admin/agents` | **v2.0** 列出所有注册的 Specialist |
| POST | `/eval/chat` | **v2.0** AgentScope 兼容评测端点 |
| GET | `/eval/health` | **v2.0** 评测端点健康检查 |
| GET | `/auth/providers` | **v2.0** 列出 SSO 提供商 |
| GET | `/auth/login/{provider}` | **v2.0** OAuth2 授权码流程入口 |
| GET | `/auth/callback` | **v2.0** OAuth2 回调处理 |
| POST | `/auth/refresh` | **v2.0** 刷新 Access Token |
| GET | `/auth/me` | **v2.0** 获取当前用户信息 |
| POST | `/auth/logout` | **v2.0** 登出 |

### 多轮对话

```bash
# 第一轮
curl -X POST http://localhost:8000/agent/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "My name is Alice"}'

# 响应中拿到 session_id，第二轮带上
curl -X POST http://localhost:8000/agent/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "What is my name?", "session_id": "a1b2c3d4-..."}'
```

### 带历史记录的对话

```bash
curl -X POST http://localhost:8000/agent/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Tell me more about that.",
    "history": [
      {"role": "user", "content": "What is quantum computing?"},
      {"role": "assistant", "content": "Quantum computing uses qubits..."}
    ]
  }'
```

---

## API 认证

开发环境下认证默认关闭。启用时设置环境变量：

```bash
export AIAGENT_API_KEY="your-secret-api-key"
```

请求时携带：

```bash
curl -H "X-API-Key: your-secret-api-key" http://localhost:8000/agent/chat -d '...'
# 或
curl -H "Authorization: Bearer your-secret-api-key" http://localhost:8000/agent/chat -d '...'
```

---

## MCP 协议对接指南（v2.0）

### 架构概览

MCP (Model Context Protocol) 是一个基于 JSON-RPC 2.0 的开放协议，用于 AI Agent 与外部工具服务器之间的标准化通信。本项目 **从零实现了完整的 MCP 协议栈**，不依赖任何第三方 MCP SDK。

```
┌─────────────────────────────────────────────────────────┐
│                     Your AI Agent                        │
│  ┌──────────┐  ┌──────────────┐  ┌───────────────────┐ │
│  │ToolRegistry│  │MCPToolDefinition│  │  MCPClient      │ │
│  │ (local)   │  │ (ToolDefinition) │  │  (JSON-RPC 2.0) │ │
│  └──────────┘  └──────┬─────────┘  └────────┬──────────┘ │
└───────────────────────┼─────────────────────┼────────────┘
                        │                     │
            ┌───────────┘                     └──────────────┐
            │                                                │
    ┌───────┴──────────┐                          ┌─────────┴──────────┐
    │  MCP Server A     │                          │  MCP Server B       │
    │  (stdio 子进程)    │                          │  (HTTP SSE 远程)     │
    │  lookup_customer  │                          │  knowledge_search   │
    └──────────────────┘                          └────────────────────┘
```

**核心设计原则：Agent 完全不知道工具是本地的还是远程的。** MCPToolDefinition 继承 ToolDefinition，远程 MCP 工具通过它无缝接入 ToolRegistry，ReAct 循环零改动。

### 场景一：连接外部 MCP Server（Agent 作为 Client）

将外部 MCP Server 的工具纳入你的 Agent：

```python
import asyncio
from src.mcp.client.client import MCPClient
from src.mcp.client.transports.stdio import StdioClientTransport
from src.mcp.integration.tool_bridge import register_mcp_tools
from src.agent.runtime import get_runtime

async def main():
    # 1. 启动 MCP Server 子进程并连接
    transport = StdioClientTransport(
        command="python",
        args=["-m", "src.mcp.integration.server_launcher", "--transport", "stdio"],
    )
    client = MCPClient(transport)
    await client.connect()

    # 2. 发现并注册远程工具到本地 Agent
    runtime = await get_runtime()
    registered = await register_mcp_tools(
        client,
        runtime.tool_registry,
        namespace="crm",  # 远程工具加 crm_ 前缀，避免与本地工具冲突
    )
    print(f"Registered MCP tools: {registered}")
    # ['crm_lookup_customer', 'crm_lookup_order', 'crm_lookup_product', ...]

    # 3. 正常使用 Agent — 它会自动调用远程工具！
    result = await runtime.chat("Look up customer C001 and check their orders")
    print(result["response"])

asyncio.run(main())
```

### 场景二：暴露 Agent 工具给外部（Agent 作为 Server）

将你 Agent 的工具暴露给 Claude Desktop 或其他 AI Agent：

```bash
# 1. 启动 MCP Server（stdio 模式）
python -m src.mcp.integration.server_launcher --transport stdio
```

在 Claude Desktop 的配置文件中添加：
```json
{
  "mcpServers": {
    "aiagent-crm": {
      "command": "python",
      "args": ["-m", "src.mcp.integration.server_launcher", "--transport", "stdio"]
    }
  }
}
```

Claude Desktop 重启后即可使用你暴露的 5 个 CRM 工具。

### 场景三：自定义 MCP Server 工具

创建你自己的 MCP Server，暴露任意工具：

```python
from src.mcp.server.server import MCPServer
from src.mcp.types import MCPTool

# 创建 Server
server = MCPServer(name="my-tools", version="1.0.0")

# 注册自定义工具
def get_database_stats(table: str) -> dict:
    # 你的业务逻辑
    return {"table": table, "rows": 12345, "size_mb": 256}

server.register_tool(
    name="db_stats",
    description="Get statistics for a database table",
    handler=get_database_stats,
    input_schema={
        "type": "object",
        "properties": {
            "table": {"type": "string", "description": "Table name"},
        },
        "required": ["table"],
    },
)

# 以 stdio 模式启动
import asyncio
asyncio.run(server.serve_stdio())
```

### MCP 协议分层

| 层 | 文件 | 说明 |
|---|---|---|
| JSON-RPC 2.0 消息 | `src/mcp/protocol/jsonrpc.py` | Request / Response / Notification / Batch |
| 错误码 | `src/mcp/protocol/errors.py` | -32700 到 -32000 标准码 + MCP 扩展码 |
| 生命周期 | `src/mcp/protocol/lifecycle.py` | initialize 握手 + 能力协商 |
| Server 核心 | `src/mcp/server/server.py` | 消息路由 + 方法分发 |
| Server 传输 | `src/mcp/server/transports/` | stdio / HTTP+SSE / WebSocket |
| Client 核心 | `src/mcp/client/client.py` | 连接 + 握手 + 请求/响应 + 重连 |
| Client 传输 | `src/mcp/client/transports/` | 子进程 stdio / HTTP / WebSocket |
| 工具桥接 | `src/mcp/integration/tool_bridge.py` | MCPToolDefinition → ToolDefinition |
| Server 启动器 | `src/mcp/integration/server_launcher.py` | CLI 入口 + 预置场景 |

### 工具发现流程

```
Client                                    Server
  │                                          │
  │──── initialize ────────────────────────>│
  │     {protocolVersion, capabilities}     │
  │<─── {serverInfo, capabilities} ────────│
  │                                          │
  │──── initialized (notification) ────────>│
  │                                          │
  │──── tools/list ────────────────────────>│
  │<─── {tools: [{name, description,        │
  │              inputSchema}]} ───────────│
  │                                          │
  │──── tools/call {name, arguments} ──────>│
  │<─── {content: [...], isError: false} ───│
```

---

## 多 Agent 协作指南（v2.0）

### 核心概念

```
SupervisorAgent（规划者）
    │
    │  用户目标: "分析 CloudMetrics 进军东南亚市场的可行性"
    │
    ▼
TaskGraph (DAG) ──── TaskGraphEngine 执行
    │
    ├── Level 0 (并行)
    │   ├── ResearchAgent: "搜索东南亚 SaaS 市场规模"     [web_search]
    │   ├── ResearchAgent: "搜索新加坡竞品"               [web_search]
    │   ├── ResearchAgent: "搜索印尼竞品"                 [web_search]
    │   ├── ResearchAgent: "搜索新加坡法规"               [web_search]
    │   └── ResearchAgent: "搜索印尼法规"                 [web_search]
    │
    ├── Level 1 (依赖 Level 0 完成后执行)
    │   ├── DataAgent: "计算 TAM/SAM/SOM 预测"           [calculator]
    │   ├── DataAgent: "竞争格局分析"                     [calculator + stocks]
    │   └── ResearchAgent: "法规要求汇总"
    │
    └── Level 2 (依赖 Level 1)
        └── ResearchAgent: "综合建议"
            │
            ▼
    SupervisorAgent.synthesize() → 最终报告
```

### Specialist Agent 能力划分

| Specialist | 工具 | 角色定位 | max_iterations |
|---|---|---|---|
| ResearchAgent | `web_search` | 信息搜集、引用来源、事实核验 | 5 |
| DataAgent | `calculator`, `weather`, `stocks` | 精确计算、数据格式化、财务分析 | 5 |
| BrowserAgent | `browser` | 网页交互、表单填充、动态内容提取 | 8 |

### 协作模式

| 模式 | 实现方式 | 适用场景 |
|---|---|---|
| **并行扇出** (默认) | 同一拓扑层级的所有 Task 通过 `asyncio.gather` 并发执行 | 独立研究任务 |
| **串行交接** | DAG 边天然保证：前置 Task 的输出 → 后置 Task 的 input_context | 需要前置结果的后续分析 |
| **辩论共识** | 两个不同 Specialist 执行相同 Task，Supervisor 综合双方结果 | 高风险决策 |

### 失败恢复链

```
单 Task 失败
  ├── 1. 重试 (指数退避: 2s → 4s → 8s)
  ├── 2. 重分配 (换一个 Specialist 类型)
  ├── 3. 子分解 (将复杂 Task 拆成子 DAG)
  ├── 4. 跳过 (短任务无法再拆)
  └── 5. 升级 (标记 Graph，Supervisor 尽力回答)
```

安全机制：DFS 环检测 + 最大 DAG 深度 3 层 + 单 Task 超时 + 总超时。

### 代码示例

```python
import asyncio
from src.multi_agent.orchestrator import OrchestratorEngine
from src.llm.factory import create_provider
from src.config.settings import get_settings

async def main():
    settings = get_settings()
    llm = create_provider(settings)

    # 创建编排器
    orchestrator = OrchestratorEngine(llm, enable_browser=False)

    # 执行复杂目标
    result = await orchestrator.execute(
        "Should our SaaS company CloudMetrics enter the Southeast Asian market? "
        "Analyze competitors, regulatory environment, and revenue potential in Singapore and Indonesia."
    )

    print(f"Response:\n{result['response']}")
    print(f"Tasks: {result['metrics']['total_tasks']}")
    print(f"Completed: {result['metrics']['completed_tasks']}")
    print(f"Duration: {result['metrics']['total_duration_ms']}ms")

asyncio.run(main())
```

### 自定义 Specialist

```python
from src.multi_agent.specialists.custom import CustomSpecialist

# 创建一个只带 calculator 和 weather 的自定义专家
weather_analyst = CustomSpecialist(
    name="WeatherAnalyst",
    role_description="You analyze weather patterns and their business impact.",
    tool_names=["calculator", "weather"],
    llm_provider=llm,
    max_iterations=5,
)

orchestrator.register_specialist("weather", weather_analyst)
```

### 高级场景：多 Agent + MCP 联动

```python
# 1. 连接远程 MCP Server 获取 CRM 工具
from src.mcp.client.client import MCPClient
from src.mcp.client.transports.stdio import StdioClientTransport
from src.mcp.integration.tool_bridge import register_mcp_tools

async def setup_hybrid_agent():
    runtime = await get_runtime()

    # 连接 MCP CRM Server
    transport = StdioClientTransport(
        command="python",
        args=["-m", "src.mcp.integration.server_launcher"],
    )
    mcp_client = MCPClient(transport)
    await mcp_client.connect()

    # 注册远程 CRM 工具到本地
    await register_mcp_tools(mcp_client, runtime.tool_registry, namespace="crm")

    # 创建多 Agent 编排器，其中一个 Specialist 可以使用 CRM 工具
    orchestrator = OrchestratorEngine(runtime.llm)
    orchestrator.register_specialist("crm_agent", CustomSpecialist(
        name="CRMAgent",
        role_description="Customer data specialist with CRM access.",
        tool_names=["web_search"],  # 加上前面注册的 crm_* 工具
        llm_provider=runtime.llm,
    ))

    # 执行结合 CRM 数据 + 外部研究的复杂任务
    result = await orchestrator.execute(
        "Analyze our top 3 enterprise customers' order patterns "
        "and research their industry trends. Provide upsell recommendations."
    )
```

---

## 可插拔基础设施（v2.0）

### 设计模式

所有基础实施后端遵循相同的 ABC 模式（与 LLM Provider 一致）：

```
Config key → Factory/Init → ABC → Runtime
    │              │           │
memory.short_term.store: "redis"  →  SessionStoreBackend  →  SessionStore
memory.long_term.store: "milvus"  →  VectorStore         →  LongTermMemory
observability.audit.store: "postgres"  →  AuditStoreBackend  →  AuditLogger
```

切换后端只需修改一个配置值，代码零改动。连接失败时自动回退到内存/文件模式。

### 会话持久化（Redis）

```yaml
memory:
  short_term:
    store: redis                 # 从 memory 切换为 redis
    redis_url: "redis://localhost:6379/0"
    session_ttl_seconds: 3600
```

本地部署 Redis：
```bash
# Windows (Docker)
docker run -d --name redis -p 6379:6379 redis:7-alpine

# 验证连接
redis-cli ping  # 应返回 PONG
```

### 向量存储（Milvus）

```yaml
memory:
  long_term:
    enabled: true
    store: milvus                # 从 memory 切换为 milvus
    milvus_host: "localhost"
    milvus_port: 19530
    milvus_collection: "aiagent_memories"
    milvus_dimension: 1536       # text-embedding-3-small 维度
```

本地部署 Milvus：
```bash
# Windows (Docker)
docker run -d --name milvus-standalone \
  -p 19530:19530 -p 9091:9091 \
  milvusdb/milvus:latest
```

也可使用 ChromaDB（轻量级）：
```yaml
memory:
  long_term:
    store: chromadb
```

### 审计存储（PostgreSQL）

```yaml
observability:
  audit:
    store: postgres              # 从 file 切换为 postgres
    postgres_url: "postgresql+asyncpg://postgres:postgres@localhost:5432/aiagent"
    audit_table: "audit_events"
```

本地部署 PostgreSQL：
```bash
# Windows (Docker)
docker run -d --name postgres \
  -e POSTGRES_PASSWORD=postgres -p 5432:5432 \
  postgres:16-alpine

# 创建数据库
docker exec -it postgres createdb -U postgres aiagent
```

表结构会自动创建（CREATE TABLE IF NOT EXISTS），无需手动迁移。

---

## RLHF 人类反馈强化学习（v2.0）

### 概述

RLHF 模块提供完整的反馈收集 → 偏好数据集构建 → DPO 训练数据导出流程，零第三方 RLHF 框架依赖。

**核心能力：**

| 组件 | 用途 |
|---|---|
| `FeedbackCollector` | 自动捕获交互上下文 + 多维度评分 |
| `PreferenceDataset` | 从评分数据构建偏好对，导出训练数据 |
| `RLHFStore` | 可插拔存储后端（内存 / JSONL 文件） |

### 评分类型

| 类型 | 说明 |
|---|---|
| **thumbs** | 赞/踩（score: 1.0 或 0.0） |
| **stars** | 1-5 星评分 |
| **pairwise** | 两两比较（选 A 或 B） |
| **free_text** | 开放式文本反馈 |

### 自动上下文捕获

AgentRuntime 在每次 `chat()` 调用后自动捕获上下文，返回 `message_id` 用于后续评分：

```python
from src.agent.runtime import AgentRuntime

agent = AgentRuntime()
result = await agent.chat("What is machine learning?")
message_id = result["message_id"]  # 自动捕获

# 用户对回答满意，点赞
await agent.rate_response(
    message_id=message_id,
    rating_type="thumbs",
    score=1.0,
    comment="Exactly what I needed!",
)

# 或五星评分
await agent.rate_response(
    message_id=message_id,
    rating_type="stars",
    score=4.5,
    comment="Good but could be more detailed",
)
```

### 直接使用 FeedbackCollector

```python
from src.rlhf.collector import FeedbackCollector
from src.rlhf.stores.memory_store import InMemoryRLHFStore
from src.rlhf.types import Rating

store = InMemoryRLHFStore()
collector = FeedbackCollector(store)

# 捕获上下文
ctx = collector.capture_context(
    session_id="abc",
    user_query="What is RAG?",
    agent_response="RAG is Retrieval-Augmented Generation...",
    agent_iterations=3,
    tool_calls=[{"tool": "web_search", "arguments": {"query": "RAG explained"}}],
    tokens_used=450,
    latency_ms=2300,
    model="gpt-4o",
)

# 评分
feedback = await collector.rate(ctx["message_id"], Rating.thumbs_up("Great!"))
```

### 两两比较

```python
# 比较两个不同模型的回答
fb_a, fb_b = await collector.compare_pairwise(
    session_id="s1",
    user_query="Explain quantum computing",
    response_a="Quantum computing uses qubits...",  # GPT-4 的回答
    response_b="Quantum computing is computing using quantum phenomena...",  # Claude 的回答
    preferred_index=0,  # 用户选 A
)
```

### 导出偏好数据集

支持三种导出格式：

```python
from src.rlhf.preference_dataset import PreferenceDataset

dataset = PreferenceDataset(store)

# 导出为 HuggingFace TRL (DPOTrainer) 格式
await dataset.export_huggingface(
    output_path="data/preferences_hf",
    min_score_delta=1.0,
    train_split=0.9,
)

# 导出为 OpenAI 微调格式
await dataset.export_openai(
    output_path="data/openai_finetune.jsonl",
    min_score_delta=1.0,
)

# 导出为通用 JSONL（含完整评分元数据）
await dataset.export_jsonl(
    output_path="data/preferences.jsonl",
    min_score_delta=1.0,
)

# 一键导出所有格式
await dataset.export_all(output_dir="data/", min_score_delta=1.0)
```

**导出格式示例：**

```jsonl
// HuggingFace TRL 格式 (train.jsonl)
{"prompt": "What is Python?", "chosen": "Python is a high-level programming language.", "rejected": "Python is a snake."}

// OpenAI 微调格式 (.jsonl)
{"messages": [{"role": "user", "content": "What is Python?"}, {"role": "assistant", "content": "Python is a high-level programming language."}]}
```

### 反馈统计

```python
stats = await collector.get_stats()
# {
#     "total_feedback": 150,
#     "average_score": 4.1,
#     "score_distribution": {"1": 5, "2": 10, "3": 20, "4": 50, "5": 65},
#     "thumbs_up": 120,
#     "thumbs_down": 30,
#     "pending_review": 15,
#     "sessions_with_feedback": 45,
# }
```

### RLHF 存储后端

| 后端 | 适用场景 | 配置 |
|---|---|---|
| `InMemoryRLHFStore` | 开发/测试 | 默认 |
| `FileRLHFStore` | 单机生产（JSONL 追加） | `FileRLHFStore("data/rlhf_feedback.jsonl")` |

### API 端点

```
POST   /agent/feedback              # 提交评分（thumbs/stars/pairwise）
GET    /agent/feedback/stats        # 获取反馈统计
GET    /agent/feedback/list         # 查询反馈列表（支持 session_id/status 过滤）
POST   /admin/preferences/export    # 导出偏好数据集
```

```bash
# 提交反馈
curl -X POST http://localhost:8000/agent/feedback \
  -H "Content-Type: application/json" \
  -d '{"message_id": "a1b2c3d4e5f6", "rating_type": "thumbs", "score": 1.0, "comment": "Perfect!"}'

# 导出偏好数据集
curl -X POST http://localhost:8000/admin/preferences/export \
  -H "Content-Type: application/json" \
  -d '{"format": "all", "output_dir": "data/", "min_score_delta": 1.0}'
```

### 配置

```yaml
rlhf:
  enabled: true                     # 是否启用 RLHF 反馈收集
```

---

## 多模态支持（v2.0）

### 概述

多模态模块支持图片理解（Vision）、文字转语音（TTS）和语音转文字（ASR），使用 OpenAI Vision/Whisper/TTS API。

### 图片理解（Vision）

```python
from src.multimodal.content_builder import build_user_message, build_openai_message

# 方式 1: 使用内容构建器
msg = build_user_message(
    text="What's in this chart?",
    images=["chart.png", "diagram.jpg"],  # 支持本地文件或 URL
)

# 转换为 OpenAI Vision 格式
openai_msg = build_openai_message(msg)
# {"role": "user", "content": [
#   {"type": "text", "text": "What's in this chart?"},
#   {"type": "image_url", "image_url": {"url": "data:image/png;base64,...", "detail": "auto"}},
# ]}

# 转换为 Anthropic Claude Vision 格式
from src.multimodal.content_builder import build_anthropic_message
claude_msg = build_anthropic_message(msg)

# 方式 2: 一键创建
from src.multimodal.content_builder import quick_vision_message
msg = quick_vision_message("Describe this picture", "photo.jpg")

# 方式 3: 手动构建消息
from src.multimodal.types import MultimodalMessage
msg = MultimodalMessage()
msg.add_text("What's in this image?")
msg.add_image_url("https://example.com/photo.jpg")
msg.add_image_file("local_image.png")
```

### 图片处理

```python
from src.multimodal.image_handler import load_image, validate_image_file, validate_image_url
from src.multimodal.types import ImageContent, ImageDetail

# 从文件创建 ImageContent（自动转 base64）
img = ImageContent.from_file("photo.jpg", ImageDetail.HIGH)

# 从 URL 创建
img = ImageContent.from_url("https://example.com/image.png")

# 从 bytes 创建
img = ImageContent.from_bytes(raw_bytes, "image/png")

# 验证图片
result = validate_image_file("photo.jpg")
# {"valid": True, "mime_type": "image/png", "size_bytes": 204800, "path": "photo.jpg"}

# 异步加载
img = await load_image("photo.jpg", ImageDetail.AUTO)
```

**支持的格式：** PNG, JPEG, GIF, WebP（最大 20MB）

### 文字转语音（TTS）

使用 OpenAI TTS API（tts-1 / tts-1-hd），支持 6 种声音：

```python
from src.multimodal.audio_handler import text_to_speech, save_audio
from src.multimodal.types import Voice, AudioFormat

# 生成语音
audio = await text_to_speech(
    text="Hello! Welcome to the AI Agent.",
    voice=Voice.NOVA,
    model="tts-1",
    speed=1.0,
    output_format=AudioFormat.MP3,
)

# 保存到文件
save_audio(audio, "output/hello.mp3")
```

**声音选项：** ALLOY, ECHO, FABLE, ONYX, NOVA, SHIMMER
**速度：** 0.25 ~ 4.0
**输出格式：** MP3, OPUS, AAC, FLAC, WAV, PCM

### 语音转文字（ASR）

使用 OpenAI Whisper API：

```python
from src.multimodal.audio_handler import speech_to_text, transcribe_file
from src.multimodal.types import AudioContent

# 从文件转写
text = await transcribe_file("recording.wav", language="en")

# 从 AudioContent 转写
audio = AudioContent.from_file("recording.mp3")
text = await speech_to_text(audio, language="zh", prompt="Technical discussion about AI")

# 从原始 bytes 转写
text = await speech_to_text(b"raw audio bytes")
```

### API 端点

```
POST   /agent/chat/multimodal       # 多模态聊天（支持图片）
POST   /agent/audio/speak           # 文字转语音
POST   /agent/audio/transcribe      # 语音转文字（Whisper）
```

```bash
# 多模态聊天
curl -X POST http://localhost:8000/agent/chat/multimodal \
  -H "Content-Type: application/json" \
  -d '{"text": "What is in this chart?", "images": ["https://example.com/chart.png"]}'

# 文字转语音
curl -X POST http://localhost:8000/agent/audio/speak \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello world!", "voice": "nova", "speed": 1.0}' \
  --output speech.mp3

# 语音转文字
curl -X POST http://localhost:8000/agent/audio/transcribe \
  -H "Content-Type: application/json" \
  -d '{"file_path": "recording.wav", "language": "en"}'
```

### 环境变量

```bash
OPENAI_API_KEY=sk-...       # 用于 TTS 和 ASR（Whisper）
OPENAI_BASE_URL=            # 可选：第三方代理地址
```

---

## OAuth2/OIDC 企业 SSO 集成（v2.0）

### 概述

企业级 OAuth2/OIDC 认证系统，支持多种身份提供商，JWT 令牌管理，基于中间件的请求认证和角色权限控制。

**核心能力：**

| 组件 | 用途 |
|---|---|
| `AuthHandler` | 集中式 OAuth2 流程管理器，Provider 注册 + State 验证 + 回调处理 |
| `JWTHandler` | JWT 签发/验证/刷新（HS256），支持 jose 和 PyJWT 双库自动适配 |
| `AuthMiddleware` | FastAPI BaseHTTPMiddleware，Bear Token 验证 + 用户注入 + 公开路径白名单 |
| `OAuthProvider` | 抽象基类，统一 OIDC/Google/GitHub 等不同 Provider 语义 |

### 支持的提供商

| 提供商 | 类型 | 端点发现 | 说明 |
|---|---|---|---|
| **OIDC** (Azure AD / Keycloak / Auth0) | 标准 OIDC | `.well-known/openid-configuration` 自动发现 | 支持任意符合 OIDC 标准的 IdP |
| **Google** | OAuth2 + 自定义 | 硬编码 Google 已知端点 | 从 openidconnect.googleapis.com 获取用户信息 |
| **GitHub** | OAuth2 + 自定义 | 硬编码 GitHub 已知端点 | 使用 `Accept: application/json` 头（与传统 form-encoded 不同） |

### JWT 令牌

```
Access Token:  HS256, 60 min, claims: sub/email/name/provider/roles/permissions/iat/exp/jti/type
Refresh Token: HS256, 7 day, claims: sub/iat/exp/jti/type
```

### 认证流程

```
用户 → GET /auth/login/{provider} (302 重定向到 IdP)
       │
IdP → GET /auth/callback?code=xxx&state=yyy
       │
       ├── AuthHandler 验证 state（secrets.token_urlsafe 32 bytes）
       ├── AuthHandler.exchange_code_for_token（通过 httpx）
       ├── AuthHandler.get_user_info（从 UserInfo 端点或 ID Token Claims）
       ├── JWTHandler.create_access_token + create_refresh_token
       └── 302 重定向回前端（携带 token 或设置 httpOnly cookie）
```

### API 端点

```
GET    /auth/providers                # 列出所有已注册的 SSO 提供商
GET    /auth/login/{provider}         # 启动 OAuth2 授权码流程（302 重定向）
GET    /auth/callback                 # OAuth2 回调处理（code + state 交换）
POST   /auth/refresh                  # 使用 Refresh Token 刷新 Access Token
GET    /auth/me                       # 获取当前登录用户信息
POST   /auth/logout                   # 登出（可选：通知 IdP 吊销令牌）
```

### 使用示例

```bash
# 1. 查看可用的 SSO 提供商
curl http://localhost:8000/auth/providers
# {"providers": [{"id": "azure", "name": "Azure AD", "type": "oidc"}, ...]}

# 2. 浏览器打开登录 URL
# http://localhost:8000/auth/login/azure → 302 → Microsoft 登录页

# 3. 回调后获得 token
curl -H "Authorization: Bearer eyJ..." http://localhost:8000/auth/me

# 4. 刷新 token
curl -X POST http://localhost:8000/auth/refresh \
  -H "Content-Type: application/json" \
  -d '{"refresh_token": "eyJ..."}'
```

### 角色权限控制

```python
from src.auth.middleware import require_auth

# 在路由中使用
@router.get("/admin/health")
@require_auth(roles=["admin"])
async def admin_health(request: Request):
    ...

# 从任何 Handler 中获取当前用户
from src.auth.middleware import get_current_user
user = get_current_user()  # SessionUser(sub, email, name, provider, roles, permissions)
```

### 配置

```yaml
auth:
  enabled: true                       # 是否启用认证中间件
  protect_all: false                  # true = 除白名单外都需要认证
  secret_key: "${AIAGENT_JWT_SECRET}" # JWT 签名密钥（生产环境使用强随机值）
  oidc:                               # 通用 OIDC（Azure AD, Keycloak, Auth0...）
    enabled: false
    name: "azure"
    client_id: ""
    client_secret: ""
    discovery_url: "https://login.microsoftonline.com/{tenant}/v2.0"
    scopes: ["openid", "email", "profile"]
  google:
    enabled: false
    client_id: ""
    client_secret: ""
    scopes: ["openid", "email", "profile"]
  github:
    enabled: false
    client_id: ""
    client_secret: ""
    scopes: ["user:email"]
```

### 中间件架构

```
Request → CorrelationID → AuthMiddleware（验证 Bearer Token）
           │                        │
           └── Rate Limit ──→ Error Handler ──→ Route Handler
                                    │
                              request.state.user  # 注入当前用户
```

公开路径白名单：`/docs, /redoc, /openapi.json, /admin/health, /auth/*, /eval/*`

---

## AgentScope 评测平台对接（v2.0）

### 概述

将 aiagent 无缝接入用户已有的 AgentScope 评测平台，实现自动化基准数据集测评和指标对比。通过协议适配层 + SDK Trace Reporter 实现双向对接。

**核心能力：**

| 组件 | 文件 | 用途 |
|---|---|---|
| `EvalAdapter` | `src/eval/adapter.py` | 协议转换：aiagent `{message}` ↔ AgentScope `{input}` / `{output}` |
| `TraceReporter` | `src/eval/trace_reporter.py` | 将 Agent 执行记录异步上报到 AgentScope SDK TraceCollector |
| 评测 API 端点 | `src/api/routes/eval.py` | AgentScope 兼容的 HTTP API（`POST /eval/chat`） |

### 协议适配

```
AgentScope 平台 → POST {input: "..."} → aiagent /eval/chat
                  │
                  ├── EvalAdapter.to_aiagent_message("...") → {"message": "..."}
                  ├── AgentRuntime.chat(message) → ChatResult
                  └── EvalAdapter.to_agentscope_response(result, trace_id, duration_ms)
                      → {"output": "...", "trace_id": "...", "duration_ms": N, "token_usage": {...}}
```

### 评测 API 端点

```
POST   /eval/chat                    # AgentScope 兼容的评测请求
GET    /eval/health                  # 返回模型、提供商、工具数量
```

```bash
# AgentScope 平台调用此端点测评 aiagent
curl -X POST http://localhost:8000/eval/chat \
  -H "Content-Type: application/json" \
  -d '{"input": "What is the capital of France?"}'
# {"output": "The capital of France is Paris.", "trace_id": "abc-123", "duration_ms": 1200, "token_usage": {...}}
```

### Trace 上报（SDK 集成）

```python
from src.eval.trace_reporter import init_trace_reporter, get_trace_reporter

# 初始化（AgentRuntime 自动调用）
reporter = init_trace_reporter(
    endpoint="http://eval-platform:8000/api/v1/sdk/traces",
    api_key="your-api-key",
    project_id="your-project",
    agent_id="aiagent-v2",
)

# 自动上报每次 chat 调用的 trace
await reporter.report_chat(
    session_id="...",
    user_message="...",
    assistant_response="...",
    tool_calls=[...],
    tokens={...},
    duration_ms=1200,
)
```

### 配置

```yaml
eval:
  enabled: false                      # 设为 true 启用评测报告
  trace_endpoint: "http://localhost:8000/api/v1/sdk/traces"
  api_key: ""
  project_id: ""
  agent_id: ""
```

---

## 前端项目（React + TypeScript + Ant Design）

### 技术栈

| 技术 | 版本 | 用途 |
|---|---|---|
| React | 18.3 | UI 框架 |
| TypeScript | 5.6 | 类型安全 |
| Vite | 6.0 | 构建工具 |
| Ant Design | 5.23 | UI 组件库 |
| react-router-dom | 6.28 | 客户端路由 |
| Zustand | 5.0 | 状态管理 |
| react-markdown | 9.0 | Markdown 渲染（AI 回答） |
| react-syntax-highlighter | 15.6 | 代码块语法高亮 |
| Axios | 1.7 | HTTP 请求（含 Bearer Token 注入 + 401 自动跳转） |

### 项目结构

```
frontend/
├── public/vite.svg
├── index.html
├── package.json
├── tsconfig.json
├── vite.config.ts                  # @ 别名 + /api 代理到 localhost:8000
└── src/
    ├── main.tsx                    # 入口：BrowserRouter + Ant Design ConfigProvider
    ├── App.tsx                     # 路由定义：/chat, /admin, /settings
    ├── assets/global.css           # 全局样式：滚动条、动画、Markdown 内容
    ├── utils/
    │   ├── api.ts                  # Axios 实例 + 拦截器 + 类型定义
    │   └── store.ts                # Zustand stores：chat + settings
    ├── components/
    │   ├── Layout.tsx              # 侧边栏 + 顶栏布局（深色 indigo 侧边栏）
    │   ├── ChatInput.tsx           # 输入区域（自动缩放、Enter 发送、Shift+Enter 换行）
    │   └── MessageBubble.tsx       # 消息气泡（Markdown 渲染、代码高亮、工具调用标签、反馈按钮）
    └── pages/
        ├── ChatPage.tsx            # 主聊天页（消息列表 + 滚动 + API 调用）
        ├── AdminPage.tsx           # 管理面板（健康状态 + 反馈统计）
        └── SettingsPage.tsx        # 设置页（API URL、模型、迭代次数、暗色模式）
```

### 启动前端

```bash
cd frontend
npm install
npm run dev        # 开发模式 → http://localhost:5173
npm run build      # 生产构建 → frontend/dist/
```

### 设计风格

- 深色侧边栏：indigo 渐变 (`#1e1b4b` → `#312e81`)
- 主色调：indigo (`#4f46e5`)
- 用户消息：紫色渐变气泡，右对齐
- AI 消息：白色背景 + 灰色边框气泡，左对齐
- 支持暗色模式切换（Zustand + localStorage 持久化）

---

## 项目结构

```
D:\aiagent\aiagent\
├── config/
│   ├── default.yaml              # 完整配置（含 v2.0 新增项）
│   └── development.yaml          # 开发环境覆盖
├── src/
│   ├── agent/                    # 核心 Agent 运行时
│   │   ├── react_loop.py         # ReAct 循环（Think→Act→Observe）
│   │   ├── runtime.py            # 组件装配器（含基础设施初始化）
│   │   ├── state.py              # AgentState / SessionState
│   │   ├── stop_conditions.py    # 循环终止逻辑
│   │   ├── dispatcher.py         # 并行工具派发
│   │   └── cli.py                # 命令行入口
│   │
│   ├── llm/                      # LLM 服务商抽象
│   │   ├── base.py               # 抽象协议 + ToolCall 模型
│   │   ├── openai_provider.py    # OpenAI 实现
│   │   ├── anthropic_provider.py # Anthropic 实现
│   │   ├── factory.py            # 服务商工厂
│   │   ├── response_parser.py    # 响应解析（含容错）
│   │   └── token_counter.py      # Token 估算
│   │
│   ├── tools/                    # 工具系统
│   │   ├── base.py               # ToolDefinition 模式
│   │   ├── registry.py           # 注册表（含模糊匹配）
│   │   ├── router.py             # 意图路由（LLM 回退）
│   │   ├── executor.py           # 执行器（超时/重试）
│   │   ├── result_normalizer.py  # 结果归一化
│   │   ├── calculator/           # 沙箱化计算器
│   │   ├── search/               # Web 搜索（Tavily/Brave）
│   │   ├── weather/              # 天气（OpenWeatherMap）
│   │   ├── stocks/               # 股票（Alpha Vantage）
│   │   └── browser/              # 浏览器自动化（Playwright）
│   │
│   ├── auth/                     # ★ OAuth2/OIDC 企业 SSO（v2.0 新增）
│   │   ├── types.py              # ProviderType, OAuth2Config, UserInfo, SessionUser
│   │   ├── jwt.py                # JWTHandler — HS256 签发/验证/刷新
│   │   ├── handler.py            # AuthHandler — 集中式 OAuth2 流程管理
│   │   ├── middleware.py          # AuthMiddleware — Bearer Token 验证 + 用户注入
│   │   └── providers/
│   │       ├── base.py           # OAuthProvider ABC
│   │       ├── oidc.py           # OIDC 通用提供商（Azure AD/Keycloak/Auth0）
│   │       ├── google.py         # Google OAuth2
│   │       └── github.py         # GitHub OAuth2
│   │
│   ├── eval/                     # ★ AgentScope 评测对接（v2.0 新增）
│   │   ├── adapter.py            # EvalAdapter — 协议转换层
│   │   └── trace_reporter.py     # TraceReporter — SDK 异步上报
│   │
│   ├── multi_agent/              # ★ 多 Agent 协作（v2.0 新增）
│   │   ├── orchestrator.py       # OrchestratorEngine — 顶层入口
│   │   ├── supervisor.py         # SupervisorAgent — LLM 任务拆解 + 综合
│   │   ├── task.py               # TaskNode + TaskGraph + 验证
│   │   ├── task_graph.py         # TaskGraphEngine — DAG 拓扑执行
│   │   ├── specialist.py         # SpecialistAgent 基类（迷你 ReAct 循环）
│   │   ├── message_bus.py        # AgentMessage + MessageBus
│   │   ├── collaboration.py      # 并行/串行/辩论 协作策略
│   │   ├── recovery.py           # 失败恢复（重试→重分配→子分解→升级）
│   │   └── specialists/
│   │       ├── research.py       # ResearchAgent — web_search
│   │       ├── data.py           # DataAgent — calculator + weather + stocks
│   │       ├── browser.py        # BrowserAgent — browser
│   │       └── custom.py         # 用户自定义 Specialist 模板
│   │
│   ├── mcp/                      # ★ 自研 MCP 协议（v2.0 新增）
│   │   ├── types.py              # Capabilities, MCPTool, ToolResult, Resource...
│   │   ├── protocol/
│   │   │   ├── jsonrpc.py        # JSON-RPC 2.0 消息模型
│   │   │   ├── errors.py         # 标准错误码 + MCP 扩展
│   │   │   └── lifecycle.py      # Initialize 握手 + 能力协商
│   │   ├── server/
│   │   │   ├── server.py         # MCPServer 核心 — 消息路由
│   │   │   ├── registry.py       # 工具/资源/提示词注册表
│   │   │   ├── transports/
│   │   │   │   ├── base.py       # ServerTransport ABC
│   │   │   │   ├── stdio.py      # stdin/stdout 子进程模式
│   │   │   │   ├── http_sse.py   # HTTP POST + SSE 流
│   │   │   │   └── websocket.py  # WebSocket 全双工
│   │   │   └── handlers/
│   │   │       ├── lifecycle.py  # initialize, ping
│   │   │       ├── tools.py      # tools/list, tools/call
│   │   │       ├── resources.py  # resources/list, resources/read
│   │   │       └── prompts.py    # prompts/list, prompts/get
│   │   ├── client/
│   │   │   ├── client.py         # MCPClient 核心 — 握手 + 发现 + 调用
│   │   │   ├── capabilities.py   # 能力发现与协商
│   │   │   └── transports/
│   │   │       ├── base.py       # ClientTransport ABC
│   │   │       ├── stdio.py      # 启动子进程作为 MCP Server
│   │   │       ├── http_sse.py   # HTTP POST + SSE 接收
│   │   │       └── websocket.py  # WebSocket 双向
│   │   └── integration/
│   │       ├── tool_bridge.py    # MCPToolDefinition（远程→本地桥接）
│   │       └── server_launcher.py # MCP Server CLI 启动器 + 预置场景
│   │
│   ├── rlhf/                     # ★ RLHF 人类反馈强化学习（v2.0 新增）
│   │   ├── types.py              # Rating, Feedback, PreferencePair 类型
│   │   ├── collector.py          # FeedbackCollector — 上下文捕获 + 评分
│   │   ├── preference_dataset.py # PreferenceDataset — DPO 训练数据导出
│   │   └── stores/
│   │       ├── base.py           # RLHFStore ABC
│   │       ├── memory_store.py   # 内存实现（线程安全）
│   │       └── file_store.py     # JSONL 文件实现（追加写入）
│   │
│   ├── multimodal/               # ★ 多模态支持（v2.0 新增）
│   │   ├── types.py              # MultimodalMessage, ImageContent, AudioContent...
│   │   ├── image_handler.py      # 图片验证/编码/加载
│   │   ├── audio_handler.py      # TTS（OpenAI）+ ASR（Whisper）
│   │   └── content_builder.py    # OpenAI/Anthropic Vision 格式转换
│   │
│   ├── memory/                   # 记忆系统
│   │   ├── session_store.py      # 会话持久化（委托给 Backend）
│   │   ├── context_manager.py    # Prompt 组装 + 截断
│   │   ├── summarizer.py         # 对话摘要
│   │   ├── long_term.py          # 长期记忆（委托给 VectorStore）
│   │   ├── session_stores/       # ★ 可插拔会话后端（v2.0 新增）
│   │   │   ├── base.py           # SessionStoreBackend ABC
│   │   │   ├── redis_store.py    # Redis 实现
│   │   │   └── memory_store.py   # 内存实现
│   │   └── vector_stores/        # ★ 可插拔向量后端（v2.0 新增）
│   │       ├── base.py           # VectorStore ABC
│   │       ├── milvus_store.py   # Milvus 实现
│   │       ├── chroma_store.py   # ChromaDB 实现
│   │       └── memory_store.py   # 内存实现（暴力余弦相似度）
│   │
│   ├── safety/                   # 安全护栏
│   │   ├── types.py              # 共享类型
│   │   ├── pipeline.py           # 护栏管道
│   │   ├── input_guards.py       # 输入护栏
│   │   └── output_guards.py      # 输出护栏
│   │
│   ├── observability/            # 可观测性
│   │   ├── logger.py             # 结构化日志
│   │   ├── metrics.py            # Prometheus 指标
│   │   ├── tracer.py             # OTel 链路追踪
│   │   ├── audit.py              # 审计日志（委托给 Backend）
│   │   ├── cost_tracker.py       # 成本追踪
│   │   └── audit_stores/         # ★ 可插拔审计后端（v2.0 新增）
│   │       ├── base.py           # AuditStoreBackend ABC
│   │       ├── postgres_store.py # PostgreSQL 实现
│   │       └── file_store.py     # 文件实现
│   │
│   ├── api/                      # HTTP API 层
│   │   ├── app.py                # FastAPI 应用工厂
│   │   ├── schemas.py            # Pydantic 模型
│   │   ├── streaming.py          # SSE 流式
│   │   ├── websocket.py          # WebSocket
│   │   ├── routes/               # 路由
│   │   │   ├── agent.py          # /agent/chat, /agent/chat/stream, /agent/multi-agent/chat
│   │   │   ├── multimodal.py     # /agent/chat/multimodal, /agent/audio/speak, /agent/audio/transcribe
│   │   │   ├── feedback.py       # /agent/feedback, /admin/preferences/export
│   │   │   ├── auth_routes.py    # ★ /auth/login, /auth/callback, /auth/refresh, /auth/me
│   │   │   ├── eval.py           # ★ /eval/chat, /eval/health (AgentScope 兼容)
│   │   │   ├── sessions.py       # /sessions
│   │   │   ├── tools.py          # /tools
│   │   │   └── admin.py          # /admin/health, /admin/config, /admin/agents
│   │   └── middleware/           # 中间件
│   │       ├── auth.py           # API Key 认证
│   │       ├── rate_limit.py     # 令牌桶限流
│   │       ├── correlation_id.py # 请求追踪 ID
│   │       └── error_handler.py  # 全局异常处理
│   │
│   ├── sandbox/                  # 沙箱执行
│   │   ├── manager.py            # 沙箱管理器
│   │   ├── docker_sandbox.py     # Docker 容器
│   │   └── process_sandbox.py    # 进程限制
│   │
│   └── config/
│       └── settings.py           # 配置加载器
│
├── frontend/                        # ★ React 前端项目（v2.0 新增）
│   ├── public/vite.svg
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   └── src/
│       ├── main.tsx                 # 入口（BrowserRouter + ConfigProvider）
│       ├── App.tsx                  # 路由（/chat, /admin, /settings）
│       ├── assets/global.css        # 全局样式
│       ├── utils/
│       │   ├── api.ts               # Axios 客户端 + 拦截器
│       │   └── store.ts             # Zustand 状态管理
│       ├── components/
│       │   ├── Layout.tsx           # 侧边栏 + 顶栏
│       │   ├── ChatInput.tsx        # 消息输入
│       │   └── MessageBubble.tsx    # 消息渲染（Markdown + 代码高亮 + 反馈）
│       └── pages/
│           ├── ChatPage.tsx         # 主聊天页面
│           ├── AdminPage.tsx        # 管理面板
│           └── SettingsPage.tsx     # 设置页面
│
├── tests/
│   ├── conftest.py               # 共享 Fixtures
│   └── unit/
│       ├── test_calculator.py    # 计算器测试（含安全性）
│       ├── test_react_loop.py    # ReAct 循环测试
│       ├── test_tool_registry.py # 工具注册表测试
│       ├── test_mcp.py           # ★ MCP 协议测试（39 tests）
│       ├── test_multi_agent.py   # ★ 多 Agent 测试（35 tests）
│       ├── test_rlhf.py          # ★ RLHF 测试（35 tests）
│       └── test_multimodal.py    # ★ 多模态测试（38 tests）
│
├── pyproject.toml
├── requirements.txt
├── Makefile
├── .env.example
└── README.md
```

---

## 开发指南

### 添加新工具

1. 创建工具目录 `src/tools/your_tool/`
2. 实现异步 handler 函数
3. 定义 `ToolDefinition`，填写名称、描述、JSON Schema、元数据
4. 在 `src/agent/runtime.py` 中注册

```python
# 示例：src/tools/your_tool/your_tool.py
from src.tools.base import ToolDefinition

async def your_handler(param1: str, param2: int = 10) -> dict:
    # 实现你的逻辑
    return {"result": "..."}

your_tool = ToolDefinition(
    name="your_tool",
    description="What this tool does and when to use it.",
    parameters={
        "type": "object",
        "properties": {
            "param1": {"type": "string", "description": "..."},
            "param2": {"type": "integer", "default": 10},
        },
        "required": ["param1"],
    },
    handler=your_handler,
    metadata={
        "category": "custom",
        "timeout_ms": 10000,
        "max_retries": 2,
        "parallelizable": True,
    },
)
```

### 将工具暴露为 MCP 工具

```python
# src/mcp/integration/server_launcher.py 中的 build_demo_scenario_server()
# 可参考其模式注册你的工具到 MCPServer

from src.mcp.server.server import MCPServer

server = MCPServer(name="my-service", version="1.0.0")
server.register_tool(
    name="my_tool",
    description="What this tool does",
    handler=my_handler,
    input_schema={
        "type": "object",
        "properties": {"arg1": {"type": "string"}},
        "required": ["arg1"],
    },
)
await server.serve_stdio()
```

### 添加新的 Specialist Agent

```python
from src.multi_agent.specialists.custom import CustomSpecialist

legal_agent = CustomSpecialist(
    name="LegalAgent",
    role_description="You are a legal research specialist...",
    tool_names=["web_search"],
    llm_provider=my_llm,
)

# 注册到编排器
orchestrator.register_specialist("legal", legal_agent)
```

### 运行测试

```bash
# 全部测试（173 tests）
make test

# 单个文件
pytest tests/unit/test_calculator.py -v
pytest tests/unit/test_mcp.py -v
pytest tests/unit/test_multi_agent.py -v
pytest tests/unit/test_rlhf.py -v
pytest tests/unit/test_multimodal.py -v

# 带覆盖率
make test-cov
```

### 代码规范

```bash
make lint       # Ruff 代码检查
make format     # Ruff 自动格式化
make typecheck  # MyPy 类型检查
```

---

## 架构决策记录

| 决策 | 选择 | 原因 |
|---|---|---|
| 推理循环 | 纯代码 while 循环 | 比 LangGraph 更简单、可调试、零框架依赖 |
| LLM 抽象 | 自定义 ABC 协议 | 避免 LangChain 锁定，30 行即可实现 |
| Web 框架 | FastAPI | 原生异步、自动文档、SSE/WS 支持 |
| 工具路由 | LLM function calling + 意图匹配回退 | LLM 覆盖 90%+，回退处理异常 |
| 状态存储 | 内存（开发）→ Redis（生产） | 渐进式复杂度 |
| 可观测性 | OpenTelemetry + Prometheus | 行业标准、供应商中立 |
| 沙箱 | Docker（高风险）/ 进程（中）/ 内联（低） | 按风险等级纵深防御 |
| **v2.0 新增** | | |
| 多 Agent 协作 | Supervisor DAG + 拓扑排序 + asyncio.gather | 纯代码哲学，零编排框架依赖 |
| MCP 协议 | JSON-RPC 2.0 从零实现 | 零第三方 SDK，完全可控 |
| 工具桥接 | MCPToolDefinition 继承 ToolDefinition | Agent 零感知远程/本地差异 |
| 基础设施抽象 | ABC + config 驱动 + 自动回退 | 与 LLM Provider 同一模式，配置切换 |
| 向量存储 | Milvus / ChromaDB / 内存 | 按部署规模灵活选择 |
| 会话持久化 | Redis / 内存 | 开发用内存，生产切 Redis |
| 审计存储 | PostgreSQL / 文件 | 开发用文件，生产切 PostgreSQL |
| **v2.0 第二阶段新增** | | |
| RLHF 反馈 | ABC RLHFStore（内存 / JSONL 文件） | 零 RLHF 框架依赖，自动构建偏好对 |
| 多模态 | OpenAI Vision + TTS + Whisper | 图片理解、语音合成、语音识别 |
| OAuth2/OIDC SSO | OAuthProvider ABC + JWT + AuthMiddleware | 多 IdP 统一接入，protect_all 全局开关 |
| AgentScope 评测对接 | EvalAdapter 协议适配 + TraceReporter SDK | 零侵入接入已有评测平台，Agent 无感知 |
| 前端项目 | React 18 + Ant Design 5 + Zustand 5 | 企业级 UI，暗色侧边栏，Markdown 代码块渲染 |

---

## 测试覆盖

| 测试文件 | 测试数 | 覆盖范围 |
|---|---|---|
| `test_calculator.py` | 9 | 算术、三角、常量、安全性（注入防御） |
| `test_react_loop.py` | 9 | Agent 状态、停止条件、序列化、会话指标 |
| `test_tool_registry.py` | 8 | 注册、去重、模糊查找、格式化、分类 |
| `test_mcp.py` **v2.0** | 39 | JSON-RPC 消息、生命周期、Server 注册表、Tool 处理器、Demo 场景、Tool Bridge、全流程集成 |
| `test_multi_agent.py` **v2.0** | 35 | Task DAG 验证、拓扑排序、MessageBus、故障恢复、DAG 执行（含 Mock）、Supervisor JSON 解析、Market Entry 场景 |
| `test_rlhf.py` **v2.0** | 35 | Rating、Feedback、PreferencePair 类型、FeedbackCollector、InMemoryRLHFStore、FileRLHFStore、PreferenceDataset 导出 |
| `test_multimodal.py` **v2.0** | 38 | ImageContent/AudioContent/MultimodalMessage 类型、图片验证、内容构建器（OpenAI + Anthropic） |
| **总计** | **173** | |

---

## 路线图

- [x] **Phase 1-3** — 项目骨架、LLM 抽象、ReAct 循环、计算器 + 搜索
- [x] **Phase 4** — FastAPI + SSE 流式 + WebSocket
- [x] **Phase 5** — 天气、股票、浏览器 Agent
- [x] **Phase 6-8** — 护栏、可观测性、审计、成本追踪、沙箱
- [x] **Phase A** — 可插拔基础设施：Redis 会话 / Milvus 向量 / PostgreSQL 审计
- [x] **Phase B-D** — 自研 MCP 协议：JSON-RPC 2.0 Server + Client + 工具桥接
- [x] **Phase E** — 多 Agent 协作：Supervisor DAG + 3 Specialist + Market Entry 场景
- [x] **Phase F** — 人类反馈强化学习（RLHF）+ 多模态支持（Vision/TTS/ASR）
- [x] **Phase G** — OAuth2/OIDC 企业 SSO 集成（3 种 Provider）
- [x] **Phase H** — AgentScope 评测平台对接（协议适配 + Trace 上报）
- [x] **Phase I** — React 前端项目（Chat / Admin Dashboard / Settings）
- [ ] 生产部署：Redis Cluster、Milvus 集群、PostgreSQL 主从
- [ ] Prompt Cache 层（跨 LLM 服务商统一缓存）
- [ ] 工具市场（插件式共享工具定义）
