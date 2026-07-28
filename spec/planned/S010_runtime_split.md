# S010 - AgentRuntime 职责拆分

| 字段 | 值 |
|------|-----|
| 状态 | planned |
| 分类 | design |
| 创建日期 | 2026-06-08 |
| 实现日期 | |

## 契约

### 行为契约

将 AgentRuntime（当前 900+ 行）拆分为职责更清晰的组件：

1. **拆出独立依赖注入函数**：
   - `get_llm()` — LLM Provider 实例
   - `get_session_store()` — 会话存储实例
   - `get_tool_registry()` — 工具注册表实例

2. **拆分 chat() 方法**：
   - `_pre_check()` — 安全护栏检查
   - `_execute()` — ReAct 循环执行
   - `_post_process()` — RLHF 捕获 + 会话保存

3. **会话标题生成提取**为独立方法 `_generate_title()`

### API 契约

对外 API 不变，仅内部重构：
```python
# 对外接口不变
runtime.chat(user_message, session_id) -> dict
runtime.chat_with_history(user_message, history) -> dict

# 内部新增依赖注入（供 FastAPI Depends 使用）
get_llm() -> LLMProvider
get_session_store() -> SessionStore
get_tool_registry() -> ToolRegistry
```

## 验收标准

- [ ] AgentRuntime 行数降至 500 行以内
- [ ] chat() 方法拆分为 _pre_check / _execute / _post_process
- [ ] 独立依赖注入函数可被 FastAPI Depends 使用
- [ ] 所有现有测试通过（行为不变）
- [ ] 会话标题生成逻辑提取为独立方法

## 实现锚点

| 文件 | 函数/类 | 说明 |
|------|---------|------|
| src/agent/runtime.py | AgentRuntime | 当前上帝对象，需拆分 |
| src/agent/runtime.py | AgentRuntime.chat() | 需拆分为 3 个子方法 |
| src/agent/runtime.py | AgentRuntime.__init__() | 需提取组件初始化为独立函数 |
| src/api/routes/agent.py | get_agent() | 当前只注入 Runtime，拆分后可细粒度注入 |

## 兼容影响

- 影响范围：内部重构，API 契约不变
- 迁移方案：不适用
- 向后兼容：是
