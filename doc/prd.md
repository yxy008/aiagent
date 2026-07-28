# PRD - AI Agent 智能体平台

## 1. 产品概述

### 1.1 产品定位

AI Agent 智能体平台是一个企业级 AI Agent 开发与运行框架，支持 ReAct 推理循环、多 Agent DAG 协作、MCP 协议自研实现、可插拔基础设施，提供从单 Agent 对话到多专家协作的完整解决方案。

### 1.2 目标用户

| 用户角色 | 使用场景 |
|---------|---------|
| AI 应用开发者 | 基于框架快速搭建 Agent 应用，调用 API 集成到业务系统 |
| 企业 IT 团队 | 部署私有化 Agent 服务，接入企业知识库和内部工具 |
| AI 研究人员 | 评估 Agent 推理能力，收集 RLHF 偏好数据 |

### 1.3 核心价值

- **开箱即用** — 20+ 内置工具，5 分钟启动 Agent 服务
- **可扩展** — MCP 协议接入远程工具，自定义 Specialist 扩展多 Agent 能力
- **可观测** — 结构化日志 + Prometheus 指标 + OTel 链路追踪 + 成本追踪
- **安全可控** — 输入/输出安全护栏 + Docker 沙箱隔离 + 速率限制

## 2. 功能模块

### 2.1 核心功能

| 模块 | 功能 | 优先级 |
|------|------|--------|
| ReAct 推理循环 | Think-Act-Observe 迭代推理，支持并行工具调用、重复检测、空回答修复 | P0 |
| 多 Agent DAG 协作 | Supervisor 规划 → DAG 拓扑分层并行执行 → LLM 综合 | P0 |
| MCP 协议 | 自研 JSON-RPC 2.0 协议栈，支持 stdio/HTTP+SSE/WebSocket 三种传输 | P0 |
| 工具系统 | 20+ 内置工具 + MCP 远程工具桥接 + 动态启停 | P0 |
| 会话管理 | 多轮对话、会话持久化、上下文窗口管理、自动摘要 | P0 |
| 流式传输 | SSE 实时推送推理过程（think_start/tool_call/tool_result/done） | P0 |

### 2.2 基础设施

| 模块 | 功能 | 优先级 |
|------|------|--------|
| 可插拔存储 | 会话(memory/Redis/MySQL)、向量(memory/ChromaDB/Milvus)、审计(file/PostgreSQL) | P1 |
| 安全护栏 | 提示注入检测、PII 扫描、关键词阻止、毒性检测、输出泄露检查 | P1 |
| 可观测性 | 结构化 JSON 日志、Prometheus 指标、OpenTelemetry 链路追踪、成本追踪 | P1 |
| 沙箱执行 | Docker/进程/inline 三级沙箱，资源限制 + 网络隔离 | P1 |
| 速率限制 | 令牌桶算法，按 RPM/TPD/并发会话数限制 | P2 |

### 2.3 增值功能

| 模块 | 功能 | 优先级 |
|------|------|--------|
| RLHF 反馈 | 点赞/星级/成对比较评分，偏好数据导出(HuggingFace/OpenAI/JSONL) | P2 |
| 多模态 | 图片理解(Vision)、文本转语音(TTS)、语音转文本(ASR) | P2 |
| 认证 | OAuth2/OIDC(GitHub/Google/Azure AD) | P2 |
| A/B 测试 | 多 Prompt 变体流量分配 | P3 |

## 3. 用户场景

### 场景 1：单 Agent 问答

```
用户 -> POST /agent/chat {"message": "北京今天天气怎么样？"}
Agent -> ReAct 循环:
  Think: 需要查询天气
  Act:   调用 weather 工具
  Observe: 北京 25°C 晴
  Think: 信息充足，生成回答
Agent <- {"response": "北京今天天气晴朗，气温25°C..."}
```

### 场景 2：多 Agent 协作分析

```
用户 -> POST /agent/multi-agent/chat {"message": "分析东南亚市场进入策略"}
Supervisor -> 规划 DAG:
  Level 0: [t1(research), t2(data)]  并行
  Level 1: [t3(依赖 t1+t2)]
Supervisor -> 综合所有 TaskResult -> 最终报告
```

### 场景 3：MCP 远程工具调用

```
Agent -> MCPClient 连接 CRM Server
Agent -> 发现 5 个 CRM 工具(crm_query_customer 等)
Agent -> 桥接到本地 ToolRegistry
Agent -> ReAct 循环中自动调用远程工具
```

### 场景 4：流式推理过程展示

```
客户端 -> POST /agent/chat/stream {"message": "...", "stream": true}
SSE 事件流:
  event: start       -> {"session_id": "xxx"}
  event: think_start -> {"iteration": 1}
  event: tool_call   -> {"tool": "weather", "arguments": {...}}
  event: tool_result -> {"result": "25°C 晴"}
  event: done        -> {"response": "北京今天..."}
```

## 4. 非功能需求

| 维度 | 指标 |
|------|------|
| 延迟 | 单轮对话 P95 < 5s（不含 LLM 推理时间） |
| 吞吐 | 单实例支持 60 RPM / 10 并发会话 |
| 可用性 | 存储后端故障时自动降级到内存模式，Agent 始终可用 |
| 安全 | Docker 沙箱网络隔离，输入护栏阻断提示注入 |
| 可观测 | 100% 请求有 trace_id，关键节点有结构化日志 |

## 5. 版本规划

| 版本 | 内容 | 状态 |
|------|------|------|
| v1.0 | ReAct 循环 + 工具系统 + FastAPI + 流式传输 | 已完成 |
| v2.0 | 多 Agent DAG + MCP 协议 + 可插拔存储 + 安全护栏 + 可观测性 | 已完成 |
| v3.0 | Prompt Cache + 工具市场 + 生产集群化 | 规划中 |

## 6. 术语表

| 术语 | 含义 |
|------|------|
| ReAct | Reasoning + Action，推理-行动循环 |
| DAG | 有向无环图，用于任务依赖编排 |
| MCP | Model Context Protocol，模型上下文协议 |
| Specialist | 专家 Agent，负责特定领域的任务执行 |
| Supervisor | 监督 Agent，负责任务规划和结果综合 |
| RLHF | 基于人类反馈的强化学习 |
| SSE | Server-Sent Events，服务端推送事件 |
