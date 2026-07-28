# S002 - ReAct 推理循环

| 字段 | 值 |
|------|-----|
| 状态 | implemented |
| 分类 | design |
| 创建日期 | 2026-01-15 |
| 实现日期 | 2026-02-01 |

## 契约

### 行为契约

ReAct 循环执行 Think -> Act -> Observe 迭代，直到满足终止条件：

1. **Think**: LLM 分析当前上下文，决定调用工具或直接回答
2. **Act**: 执行工具调用（可并行），记录结果
3. **Observe**: 将工具结果反馈给 LLM，进入下一轮

**终止条件**（任一满足即停止）：
- LLM 返回最终回答（无 tool_calls）
- 达到最大迭代次数（默认 10）
- 超出循环超时时间（默认 120s）
- LLM 调用异常（尝试合成已有信息）

**重复调用检测**：相同工具+参数组合不重复执行，返回错误提示。

**空回答修复**：LLM 在文本中提到工具但未实际调用时，追加提示要求重新调用。

### API 契约

```python
# 入口
react_loop.run(user_message: str, session: SessionState) -> dict

# 返回值
{
    "response": str,           # 最终回答
    "iterations": int,         # 推理迭代次数
    "tool_calls": list,        # 工具调用历史
    "errors": list,            # 错误列表
    "tokens": dict,            # token 使用统计
    "system_prompt": str,      # 系统提示
    "rounds": list[dict],      # 每轮详情（含 round/llm_text_content/llm_raw_response/tool_calls）
    "messages_context": list[dict],  # 完整对话消息上下文（含 index/role/content/tool_calls）
    "final_prompt_type": str,  # 终止方式描述
}
```

## 验收标准

- [x] 循环在 LLM 返回最终回答时正确终止
- [x] 循环在达到最大迭代次数时强制终止并合成回答
- [x] 循环在超时时强制终止
- [x] 相同工具+参数组合不重复执行
- [x] 可并行工具通过 asyncio.gather 并发执行
- [x] 不可并行工具（如 browser）顺序执行
- [x] LLM 文本中提到工具但未调用时自动修复
- [x] token 消耗正确累加到会话指标
- [x] 测试文件：tests/unit/test_react_loop.py（9 tests 历史）+ test/test_react_loop.py（TDD 验收测试）

## 实现锚点

| 文件 | 函数/类 | 说明 |
|------|---------|------|
| src/agent/react_loop.py | ReActLoop.run() | 主循环入口 |
| src/agent/react_loop.py | ReActLoop._execute_tools() | 工具执行（并行/顺序分流） |
| src/agent/react_loop.py | ReActLoop._execute_single_tool() | 单工具执行（含重复检测） |
| src/agent/react_loop.py | ReActLoop._force_final_answer() | 强制合成最终回答 |
| src/agent/state.py | AgentState | 循环内可变状态 |
| src/agent/stop_conditions.py | StopChecker.check() | 终止条件检查 |
| src/agent/runtime.py | AgentRuntime.chat() | 上层入口，调用 react_loop.run() |

## 兼容影响

- 影响范围：无，内部模块
- 迁移方案：不适用
- 向后兼容：是
