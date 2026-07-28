# Spec 状态账本

本目录管理项目所有行为规范的完整生命周期。

## 状态分类

| 状态 | 目录 | 含义 |
|------|------|------|
| `governance` | `spec/governance/` | 治理提案，尚未确认是否实施 |
| `planned` | `spec/planned/` | 已确认，待编码实现 |
| `implemented` | `spec/implemented/` | 已实现，代码与 spec 一致 |
| `archived` | `spec/archived/` | 历史归档，不再活跃 |

## 状态流转

```
governance ──[评审通过]──> planned ──[实现完成+测试通过]──> implemented ──[版本发布]──> archived
                              ^                                  │
                              └──────[实现与spec不一致]──────────┘
```

## Spec 条目模板

每个 spec 文件必须包含以下字段：

```markdown
# S<编号> - <标题>

| 字段 | 值 |
|------|-----|
| 状态 | governance / planned / implemented / archived |
| 分类 | bug / design / breaking / root-cause |
| 创建日期 | YYYY-MM-DD |
| 实现日期 | YYYY-MM-DD 或空 |

## 契约

### API 契约
（接口签名、请求/响应格式、状态码）

### 行为契约
（输入/输出/副作用/边界条件）

## 验收标准

- [ ] 标准1
- [ ] 标准2

## 实现锚点

| 文件 | 函数/类 | 说明 |
|------|---------|------|
| src/xxx.py | func_name | 具体作用 |

## 兼容影响

- 影响范围：
- 迁移方案：
- 向后兼容：是/否
```

## 当前 Spec 清单

### governance（治理提案，待评审）

| 编号 | 标题 | 分类 | 文件 |
|------|------|------|------|
| S006 | Prompt Cache 跨 LLM 统一缓存 | design | `spec/governance/S006_prompt_cache.md` |
| S007 | 工具市场插件式共享定义 | breaking | `spec/governance/S007_tool_marketplace.md` |
| S008 | 生产部署集群化 | design | `spec/governance/S008_production_cluster.md` |

### planned（已确认，待实现）

| 编号 | 标题 | 分类 | 关联根因 | 文件 |
|------|------|------|---------|------|
| S009 | 异常处理策略统一 | design | RC001 | `spec/planned/S009_exception_handling.md` |
| S010 | AgentRuntime 职责拆分 | design | RC002 | `spec/planned/S010_runtime_split.md` |
| S011 | Session 后端序列化一致性 | breaking | I013 | `spec/planned/S011_session_serialization.md` |

### implemented（已实现，代码与 spec 一致）

| 编号 | 标题 | 分类 | 文件 |
|------|------|------|------|
| S002 | ReAct 推理循环 | design | `spec/implemented/S002_react_loop.md` |
| S003 | 多 Agent DAG 协作 | design | `spec/implemented/S003_multi_agent_dag.md` |
| S004 | MCP 协议自研实现 | design | `spec/implemented/S004_mcp_protocol.md` |
| S005 | 可插拔基础设施 | design | `spec/implemented/S005_pluggable_infra.md` |

### archived（历史归档）

| 编号 | 标题 | 原始阶段 | 文件 |
|------|------|---------|------|
| S-ARCH-001 | 项目骨架与核心循环 | Phase 1-3 | `spec/archived/S-ARCH-001_project_skeleton.md` |
| S-ARCH-002 | FastAPI 与流式接口 | Phase 4 | `spec/archived/S-ARCH-002_fastapi_streaming.md` |
| S-ARCH-003 | 安全护栏与可观测性 | Phase 6-8 | `spec/archived/S-ARCH-003_safety_observability.md` |

## 对账规则

详见 [AGENTS.md](../AGENTS.md) 第 4 节。
