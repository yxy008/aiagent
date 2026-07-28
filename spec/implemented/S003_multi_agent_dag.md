# S003 - 多 Agent DAG 协作

| 字段 | 值 |
|------|-----|
| 状态 | implemented |
| 分类 | design |
| 创建日期 | 2026-03-01 |
| 实现日期 | 2026-03-15 |

## 契约

### 行为契约

三阶段协作流程：

1. **规划阶段** — SupervisorAgent 将用户目标分解为 TaskGraph（DAG）
   - LLM 输出 JSON 格式的 tasks + dependencies
   - 最多 2 层依赖深度
   - 规划失败降级为两任务串行图

2. **执行阶段** — TaskGraphEngine 按拓扑层级并行执行
   - Kahn 算法拓扑分层
   - 同层任务 asyncio.gather 并行
   - 上游结果注入下游 input_context
   - 单任务超时 + 指数退避重试

3. **综合阶段** — SupervisorAgent 将所有 TaskResult 合成为最终答案
   - LLM 综合生成连贯报告
   - 综合失败降级为原始结果拼接

**DAG 验证**：重复 ID / 缺失依赖 / 环路检测（DFS 三色标记法） / 深度限制

**失败恢复链**：重试(2^attempt秒) -> 重分配 -> 子分解 -> 跳过 -> 升级

### API 契约

```python
# 入口
orchestrator.execute(goal: str) -> dict

# 返回值
{
    "response": str,           # 最终综合回答
    "task_graph": {            # 任务图结构
        "goal": str,
        "tasks": [{"id", "description", "assigned_agent", "dependencies"}]
    },
    "metrics": {
        "total_tasks": int,
        "completed_tasks": int,
        "failed_tasks": int,
        "plan_duration_ms": float,
        "execution_duration_ms": float,
        "synthesis_duration_ms": float,
        "total_duration_ms": float,
    }
}

# HTTP 端点
POST /multi-agent/execute  {"goal": str, "session_id": str | None} -> 上述 dict + goal/results/session_id 字段
GET  /multi-agent/agents   -> {"agents": list, "available": bool}
```

**消息类型**（MessageBus）：TASK_ASSIGNMENT / TASK_RESULT / TASK_QUERY / CONTEXT_REQUEST / CONTEXT_RESPONSE / PROGRESS_UPDATE / ERROR_ALERT / CANCEL_TASK / HEARTBEAT

## 验收标准

- [x] SupervisorAgent 能将复杂目标分解为带依赖的 TaskGraph
- [x] TaskGraph 验证能检测环路、重复 ID、缺失依赖
- [x] 拓扑分层正确（Kahn 算法）
- [x] 同层任务并行执行（asyncio.gather）
- [x] 上游结果正确注入下游 input_context
- [x] 单任务超时和重试机制生效
- [x] 规划失败降级为兜底图
- [x] 综合失败降级为原始拼接
- [x] 测试文件：tests/unit/test_multi_agent.py（35 tests 历史）+ test/test_orchestrator.py + test/test_task_graph.py（TDD 验收测试）

## 实现锚点

| 文件 | 函数/类 | 说明 |
|------|---------|------|
| src/multi_agent/orchestrator.py | OrchestratorEngine.execute() | 顶层编排入口 |
| src/multi_agent/supervisor.py | SupervisorAgent.plan() | LLM 任务规划 |
| src/multi_agent/supervisor.py | SupervisorAgent.synthesize() | 结果综合 |
| src/multi_agent/supervisor.py | SupervisorAgent._parse_plan() | JSON 解析+容错 |
| src/multi_agent/task.py | TaskGraph.validate() | DAG 验证（环检测+深度） |
| src/multi_agent/task.py | TaskGraph._has_cycle() | DFS 三色标记环检测 |
| src/multi_agent/task_graph.py | TaskGraphEngine.execute() | DAG 逐层执行 |
| src/multi_agent/task_graph.py | TaskGraphEngine.topological_levels() | Kahn 拓扑分层 |
| src/multi_agent/task_graph.py | TaskGraphEngine._build_context() | 上下文注入 |
| src/multi_agent/task_graph.py | TaskGraphEngine._execute_task() | 单任务执行（超时+重试） |
| src/multi_agent/message_bus.py | MessageBus | 进程内 Pub/Sub 消息总线 |
| src/multi_agent/specialist.py | SpecialistAgent | 专家 Agent 基类（迷你 ReAct） |
| src/multi_agent/recovery.py | RecoveryManager | 失败恢复链 |

## 兼容影响

- 影响范围：新增模块，不影响现有单 Agent 流程
- 迁移方案：不适用
- 向后兼容：是
