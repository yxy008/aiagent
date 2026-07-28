# 接口交互文档 - AI Agent 智能体平台

## 1. 概述

- 基础 URL: `http://{host}:{port}` (默认 `http://0.0.0.0:8000`)
- 协议: HTTP/1.1 + SSE + WebSocket
- 数据格式: JSON (UTF-8)
- 认证: 可选 OAuth2/OIDC (默认关闭)

## 2. 通用约定

### 2.1 请求头

| Header | 值 | 必填 |
|--------|-----|------|
| Content-Type | application/json | 是 (POST/PUT) |
| Authorization | Bearer {token} | 仅认证开启时 |

### 2.2 统一错误响应

```json
{
  "error": "简要描述",
  "detail": "详细信息",
  "code": "ERROR_CODE"
}
```

| HTTP 状态码 | code | 含义 |
|------------|------|------|
| 400 | VALIDATION_ERROR | 请求参数校验失败 |
| 401 | UNAUTHORIZED | 未认证 |
| 404 | NOT_FOUND | 资源不存在 |
| 429 | RATE_LIMITED | 速率限制 |
| 500 | INTERNAL_ERROR | 服务内部错误 |

---

## 3. Agent 对话接口

### 3.1 非流式对话

**POST** `/agent/chat`

请求体:
```json
{
  "message": "北京今天天气怎么样？",
  "session_id": null,
  "stream": false,
  "history": null,
  "model": null,
  "temperature": null
}
```

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|------|------|------|--------|------|
| message | string | 是 | - | 用户消息，1-10000 字符 |
| session_id | string\|null | 否 | null | 会话 ID，null 则新建 |
| stream | boolean | 否 | false | 本端点必须为 false |
| history | array\|null | 否 | null | 历史 [{"role","content"}] |
| model | string\|null | 否 | null | 覆盖默认模型 |
| temperature | float\|null | 否 | null | 覆盖默认温度 [0.0, 2.0] |

响应体 (200):
```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "response": "北京今天天气晴朗，气温25°C，适合外出活动。",
  "iterations": 2,
  "tool_calls": [
    {
      "tool": "weather",
      "arguments": {"city": "北京"},
      "result_summary": "北京 25°C 晴",
      "error": null,
      "iteration": 1,
      "duration_ms": 1200
    }
  ],
  "tokens": {
    "prompt_tokens": 450,
    "completion_tokens": 120,
    "total_tokens": 570
  },
  "errors": [],
  "message_id": "msg_abc123",
  "system_prompt": "You are a helpful AI assistant...",
  "rounds": [
    {
      "iteration": 1,
      "thought": "需要查询天气",
      "tool_calls": [...],
      "observations": [...]
    }
  ],
  "messages_context": [...],
  "final_prompt_type": "normal_completion"
}
```

### 3.2 流式对话

**POST** `/agent/chat/stream`

请求体: 同 3.1（stream 建议为 true）

响应: SSE 事件流 (Content-Type: text/event-stream)

```
event: start
data: {"session_id": "abc123", "message": "北京今天天气怎么样？"}

event: think_start
data: {"iteration": 1}

event: tool_call
data: {"tool": "weather", "arguments": {"city": "北京"}, "iteration": 1}

event: tool_result
data: {"tool": "weather", "result": "北京 25°C 晴", "iteration": 1, "duration_ms": 1200}

event: think_start
data: {"iteration": 2}

event: done
data: {"response": "北京今天天气晴朗，气温25°C...", "iterations": 2, "tokens": {...}}

event: error
data: {"error": "LLM timeout", "iteration": 3}
```

| 事件类型 | 触发时机 | data 字段 |
|---------|---------|----------|
| start | 推理开始 | session_id, message |
| think_start | 每轮思考开始 | iteration |
| tool_call | 工具调用 | tool, arguments, iteration |
| tool_result | 工具返回 | tool, result, iteration, duration_ms |
| text_token | 逐 Token 输出 | token |
| done | 推理完成 | response, iterations, tokens |
| error | 发生错误 | error, iteration |

---

## 4. 多 Agent 协作接口

### 4.1 多 Agent 对话

**POST** `/agent/multi-agent/chat`

请求体:
```json
{
  "message": "分析东南亚市场进入策略"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| message | string | 是 | 用户目标 |

响应体 (200):
```json
{
  "response": "## 东南亚市场进入策略分析\n\n### 市场概况\n...",
  "task_graph": {
    "goal": "分析东南亚市场进入策略",
    "tasks": [
      {"id": "t1", "description": "研究东南亚市场概况", "assigned_agent": "research", "dependencies": []},
      {"id": "t2", "description": "收集竞争对手数据", "assigned_agent": "data", "dependencies": []},
      {"id": "t3", "description": "综合分析并制定策略", "assigned_agent": "research", "dependencies": ["t1", "t2"]}
    ]
  },
  "metrics": {
    "total_tasks": 3,
    "completed_tasks": 3,
    "failed_tasks": 0,
    "plan_duration_ms": 3200,
    "execution_duration_ms": 15000,
    "synthesis_duration_ms": 4500,
    "total_duration_ms": 22700
  }
}
```

---

## 5. 工具管理接口

### 5.1 获取工具配置

**GET** `/agent/tools/config`

响应体 (200):
```json
{
  "tools": [
    {
      "name": "weather",
      "enabled": true,
      "available": true,
      "display_name": "天气查询",
      "description_zh": "查询指定城市的天气信息",
      "category_zh": "生活服务"
    },
    {
      "name": "browser",
      "enabled": false,
      "available": false,
      "display_name": "浏览器",
      "description_zh": "自动化浏览网页",
      "category_zh": "自动化"
    }
  ]
}
```

### 5.2 更新工具启停

**PUT** `/agent/tools/config`

请求体:
```json
{
  "tools": {
    "weather": true,
    "browser": false
  }
}
```

响应体 (200):
```json
{
  "success": true,
  "updated": ["weather", "browser"]
}
```

---

## 6. 会话管理接口

### 6.1 获取会话列表

**GET** `/sessions`

响应体 (200):
```json
{
  "sessions": [
    {
      "session_id": "abc123",
      "created_at": "2026-06-01T10:00:00",
      "status": "active",
      "message_count": 5,
      "title": "北京今天天气怎么样？"
    }
  ]
}
```

### 6.2 获取会话详情

**GET** `/sessions/{session_id}`

响应体 (200):
```json
{
  "session_id": "abc123",
  "created_at": "2026-06-01T10:00:00",
  "updated_at": "2026-06-01T10:05:00",
  "status": "active",
  "title": "北京今天天气怎么样？",
  "messages": [
    {"role": "user", "content": "北京今天天气怎么样？"},
    {"role": "assistant", "content": "北京今天天气晴朗..."}
  ],
  "metrics": {
    "total_tokens": 1200,
    "total_cost": 0.003
  }
}
```

### 6.3 删除会话

**DELETE** `/sessions/{session_id}`

响应体 (200):
```json
{"success": true}
```

---

## 7. RLHF 反馈接口

### 7.1 提交反馈

**POST** `/feedback`

请求体:
```json
{
  "message_id": "msg_abc123",
  "rating_type": "thumbs",
  "score": 1,
  "comment": "回答很准确"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| message_id | string | 是 | ChatResponse 中的 message_id |
| rating_type | string | 否 | thumbs / stars / pairwise |
| score | float\|null | 否 | thumbs: 0-1, stars: 1-5 |
| comment | string | 否 | 文字评论 |
| preferred_index | int\|null | 否 | pairwise 模式: 0 或 1 |

响应体 (200):
```json
{
  "id": "fb_xyz789",
  "message_id": "msg_abc123",
  "rating": {"type": "thumbs", "score": 1},
  "status": "recorded"
}
```

### 7.2 导出偏好数据

**POST** `/feedback/export`

请求体:
```json
{
  "format": "all",
  "output_dir": "data/",
  "min_score_delta": 1.0,
  "limit": 1000
}
```

---

## 8. MCP 接口

### 8.1 发现远程工具

**GET** `/mcp/tools`

响应体 (200):
```json
{
  "tools": [
    {
      "name": "crm_query_customer",
      "description": "查询客户信息",
      "inputSchema": {
        "type": "object",
        "properties": {
          "customer_id": {"type": "string"}
        }
      }
    }
  ]
}
```

### 8.2 调用远程工具

**POST** `/mcp/call`

请求体:
```json
{
  "tool": "crm_query_customer",
  "arguments": {"customer_id": "C001"}
}
```

响应体 (200):
```json
{
  "result": {"name": "张三", "level": "VIP", "balance": 50000}
}
```

---

## 9. 多模态接口

### 9.1 多模态对话

**POST** `/multimodal/chat`

请求体:
```json
{
  "text": "这张图片里有什么？",
  "images": ["https://example.com/photo.jpg"],
  "session_id": null,
  "model": null
}
```

### 9.2 文本转语音

**POST** `/multimodal/tts`

请求体:
```json
{
  "text": "你好，世界",
  "voice": "nova",
  "speed": 1.0
}
```

响应: audio/mp3 二进制流

### 9.3 语音转文本

**POST** `/multimodal/asr`

请求体:
```json
{
  "file_path": "/tmp/recording.wav",
  "language": "zh"
}
```

响应体 (200):
```json
{"text": "你好世界"}
```

---

## 10. 健康检查

**GET** `/health`

响应体 (200):
```json
{
  "status": "ok",
  "model": "gpt-4o-mini",
  "provider": "openai",
  "tools": 20,
  "version": "2.0.0"
}
```

---

## 11. 认证接口

### 11.1 发起登录

**GET** `/auth/login/{provider}`

provider: github / google / azure

响应: 302 重定向到 OAuth2 授权页面

### 11.2 回调

**GET** `/auth/callback?code=xxx`

响应: 设置 JWT Cookie + 重定向到首页

### 11.3 获取当前用户

**GET** `/auth/me`

响应体 (200):
```json
{
  "user_id": "u_123",
  "name": "张三",
  "email": "zhangsan@example.com",
  "provider": "github"
}
```
