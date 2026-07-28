# 产品原型文档 - AI Agent 智能体平台

## 1. 整体架构

```
+------------------------------------------------------------------+
|                        客户端层 (Client)                          |
|  Web UI  |  CLI  |  API Consumer  |  SSE Client  |  WebSocket   |
+----------+------+----------------+--------------+---------------+
                              |
                         HTTP / SSE / WS
                              |
+------------------------------------------------------------------+
|                        API 层 (FastAPI)                           |
|  /agent/chat  |  /agent/chat/stream  |  /agent/multi-agent/chat  |
|  /agent/tools/config  |  /sessions  |  /feedback  |  /mcp/...   |
+------------------------------------------------------------------+
                              |
                     Depends(get_agent)
                              |
+------------------------------------------------------------------+
|                     Agent 运行时 (AgentRuntime)                    |
|  +-------------+  +-------------+  +-------------+               |
|  | ReAct Loop  |  | Safety      |  | Context     |               |
|  | Think-Act-  |  | Guardrails  |  | Manager     |               |
|  | Observe     |  | In/Out      |  | Window Mgmt |               |
|  +-------------+  +-------------+  +-------------+               |
|  +-------------+  +-------------+  +-------------+               |
|  | Tool        |  | Session     |  | RLHF        |               |
|  | Registry    |  | Store       |  | Collector   |               |
|  +-------------+  +-------------+  +-------------+               |
+------------------------------------------------------------------+
         |                    |                    |
+----------------+  +----------------+  +------------------+
|   LLM 层       |  |   工具层        |  |   存储层          |
| OpenAI         |  | 20+ 内置工具    |  | Session Store    |
| Anthropic      |  | MCP 远程工具   |  | Vector Store     |
| Azure          |  | 沙箱执行       |  | Audit Store      |
| Ollama         |  |                |  |                  |
+----------------+  +----------------+  +------------------+
```

## 2. 核心流程原型

### 2.1 单 Agent 对话流程

```
客户端                    API 层                   AgentRuntime              ReAct Loop           工具
  |                        |                          |                        |                  |
  | POST /agent/chat       |                          |                        |                  |
  | {message, session_id}  |                          |                        |                  |
  |----------------------->|                          |                        |                  |
  |                        | Depends(get_agent)       |                        |                  |
  |                        |------------------------->|                        |                  |
  |                        |                          | chat(msg, session_id)  |                  |
  |                        |                          |----------------------->|                  |
  |                        |                          |                        | Think (LLM)      |
  |                        |                          |                        |--------->        |
  |                        |                          |                        |<--------         |
  |                        |                          |                        |                  |
  |                        |                          |                        | Act: tool_call   |
  |                        |                          |                        |----------------->|
  |                        |                          |                        |                  | 执行
  |                        |                          |                        |<-----------------|
  |                        |                          |                        | result           |
  |                        |                          |                        |                  |
  |                        |                          |                        | Observe (LLM)    |
  |                        |                          |                        |--------->        |
  |                        |                          |                        |<--------         |
  |                        |                          |                        | 最终回答          |
  |                        |                          |<-----------------------|                  |
  |                        |<-------------------------| ChatResponse           |                  |
  | ChatResponse           |                          |                        |                  |
  |<-----------------------|                          |                        |                  |
```

### 2.2 多 Agent DAG 协作流程

```
客户端           Orchestrator          Supervisor         TaskGraphEngine       Specialist A    Specialist B
  |                  |                     |                     |                     |               |
  | POST /multi-agent|                     |                     |                     |               |
  | /chat            |                     |                     |                     |               |
  |----------------->|                     |                     |                     |               |
  |                  | plan(goal)          |                     |                     |               |
  |                  |-------------------->|                     |                     |               |
  |                  |                     | LLM 规划 DAG        |                     |               |
  |                  |                     |--------->           |                     |               |
  |                  |                     |<---------           |                     |               |
  |                  |<--------------------| TaskGraph            |                     |               |
  |                  |                     |                     |                     |               |
  |                  | execute(graph)      |                     |                     |               |
  |                  |------------------------------------------>|                     |               |
  |                  |                     |                     | Level 0: [A, B]    |               |
  |                  |                     |                     |---gather----------->|               |--->
  |                  |                     |                     |<---gather-----------|               |<---|
  |                  |                     |                     |                     |               |
  |                  |                     |                     | Level 1: [C]        |               |
  |                  |                     |                     |--(注入A,B结果)----->|               |
  |                  |                     |                     |<--------------------|               |
  |                  |<------------------------------------------| results dict         |               |
  |                  |                     |                     |                     |               |
  |                  | synthesize(goal, graph, results)          |                     |               |
  |                  |-------------------->|                     |                     |               |
  |                  |                     | LLM 综合生成        |                     |               |
  |                  |<--------------------| 最终报告            |                     |               |
  |<-----------------|                     |                     |                     |               |
```

### 2.3 SSE 流式事件序列

```
客户端                          StreamEmitter
  |                                  |
  | POST /agent/chat/stream          |
  |--------------------------------->|
  |                                  | event: start
  |                                  | data: {"session_id": "abc"}
  |<---------------------------------|
  |                                  |
  |                                  | event: think_start
  |                                  | data: {"iteration": 1}
  |<---------------------------------|
  |                                  |
  |                                  | event: tool_call
  |                                  | data: {"tool": "weather", "args": {...}}
  |<---------------------------------|
  |                                  |
  |                                  | event: tool_result
  |                                  | data: {"tool": "weather", "result": "25C"}
  |<---------------------------------|
  |                                  |
  |                                  | event: done
  |                                  | data: {"response": "北京今天晴..."}
  |<---------------------------------|
```

## 3. 数据模型

### 3.1 核心实体关系

```
SessionState 1---* Message
     |
     +--- AgentState (运行时状态)
     |
     +--- Metrics (Token/耗时统计)

TaskGraph 1---* TaskNode
                  |
                  +--- dependencies: [TaskNode.id]
                  |
                  +--- TaskResult (执行结果)

ToolDefinition (本地工具)
     ^
     |--- MCPToolDefinition (远程工具桥接)

AgentMessage (消息总线)
     |
     +--- type: TASK_ASSIGNMENT / TASK_RESULT / ...
     +--- sender / receiver / task_id / in_reply_to
```

### 3.2 会话状态模型

```python
class SessionState:
    session_id: str           # UUID
    title: str | None         # 会话标题
    messages: list[Message]   # 消息历史
    created_at: float         # Unix 时间戳
    updated_at: float         # Unix 时间戳
    status: str               # active / completed
    metrics: dict             # {total_tokens, total_cost, ...}
    system_prompt: str        # 当前系统提示
```

### 3.3 任务图模型

```python
class TaskNode:
    id: str                   # t1, t2, ...
    description: str          # 任务描述
    assigned_agent: str       # research / data / browser / custom
    dependencies: list[str]   # 依赖的任务 ID 列表
    priority: int             # 优先级
    expected_output: str      # 期望输出
    input_context: str        # 上游注入的上下文（运行时填充）

class TaskResult:
    task_id: str
    status: TaskStatus        # PENDING / RUNNING / SUCCESS / FAILED
    output: str
    error: str | None
    duration_ms: float
```

## 4. 页面/接口映射

| 用户操作 | HTTP 方法 | 路径 | 请求体 | 响应体 |
|---------|----------|------|--------|--------|
| 发送消息(非流式) | POST | /agent/chat | ChatRequest | ChatResponse |
| 发送消息(流式) | POST | /agent/chat/stream | ChatRequest | SSE EventStream |
| 多Agent协作 | POST | /agent/multi-agent/chat | {message} | {response, metrics} |
| 查看工具列表 | GET | /agent/tools/config | - | ToolConfigResponse |
| 切换工具启停 | PUT | /agent/tools/config | ToolConfigUpdateRequest | ToolConfigUpdateResponse |
| 查看会话列表 | GET | /sessions | - | SessionListResponse |
| 查看会话详情 | GET | /sessions/{id} | - | SessionDetailResponse |
| 删除会话 | DELETE | /sessions/{id} | - | {success} |
| 提交RLHF反馈 | POST | /feedback | FeedbackRequest | FeedbackResponse |
| 导出偏好数据 | POST | /feedback/export | PreferenceExportRequest | {files} |
| 健康检查 | GET | /health | - | HealthResponse |
| MCP工具发现 | GET | /mcp/tools | - | {tools} |
| MCP工具调用 | POST | /mcp/call | {tool, arguments} | {result} |
| 多模态对话 | POST | /multimodal/chat | MultimodalChatRequest | ChatResponse |
| TTS | POST | /multimodal/tts | TTSRequest | audio file |
| ASR | POST | /multimodal/asr | ASRRequest | {text} |
| 登录 | GET | /auth/login/{provider} | - | Redirect |
| 回调 | GET | /auth/callback | code | {token} |
