# PR 合并前 Spec 对账清单

本清单用于 PR 合并前的强制检查，确保实现与 spec 一致。

## 使用方式

每个 PR 合并前，由 reviewer 逐项检查。全部通过方可合并。

---

## 通用检查项（所有 PR 适用）

### 1. Spec 状态检查

- [ ] PR 涉及的 spec 状态是否为 `planned`（bug 类 PR 跳过此检查）
- [ ] PR 合并后 spec 状态是否需要更新为 `implemented`
- [ ] 是否存在未关联 spec 的 design/breaking 变更

### 2. 契约一致性

- [ ] spec 中声明的 API 签名与代码实现一致
- [ ] spec 中声明的返回值格式与代码实现一致
- [ ] spec 中声明的边界条件在代码中有处理
- [ ] spec 中声明的错误码/错误消息与代码一致

### 3. 验收标准覆盖

- [ ] spec 中的每条验收标准都有对应测试
- [ ] 测试文件位于 `tests/` 目录下
- [ ] 所有测试绿色通过

### 4. 实现锚点验证

- [ ] spec 中标注的文件路径与实际代码位置一致
- [ ] spec 中标注的函数名与实际函数名一致
- [ ] 如有新增文件/函数，spec 中已补充锚点

### 5. 兼容影响处理

- [ ] spec 中标注的兼容影响已在代码中处理
- [ ] 如有 breaking change，迁移方案已在 spec 中写明
- [ ] API 版本号/路由路径未发生未声明的变更

---

## 按 Issue 分类的额外检查

### bug 类 PR

- [ ] 有回归测试（先写失败用例，再修复）
- [ ] 修复不违反现有 spec 契约
- [ ] 无需更新 spec

### design 类 PR

- [ ] spec 状态已从 `planned` 更新为 `implemented`
- [ ] 新增行为有正向测试 + 边界测试
- [ ] 实现锚点已更新

### breaking 类 PR

- [ ] spec 中已写明迁移方案
- [ ] 有兼容性测试（旧接口行为 + 新接口行为）
- [ ] API 文档已同步更新
- [ ] 前端适配已完成（如涉及）

### root-cause 类 PR

- [ ] 根因 issue 已关闭
- [ ] 所有关联子 issue 已验证修复
- [ ] 根因验证测试已通过

---

## 当前 Spec 对账状态

| Spec | 状态 | 契约一致 | 验收覆盖 | 锚点准确 | 兼容处理 | 对账结果 |
|------|------|---------|---------|---------|---------|---------|
| S002 ReAct 推理循环 | implemented | 是 | tests/unit + test/ | 是 | N/A | PASS |
| S003 多 Agent DAG 协作 | implemented | 是 | tests/unit + test/ | 是 | 是 | PASS |
| S004 MCP 协议 | implemented | 是 | tests/unit + test/ | 是 | 是 | PASS |
| S005 可插拔基础设施 | implemented | 是 | tests/unit + test/ | 是 | 是 | PASS |

### 本轮对账修复记录（2026-07-28）

| Spec | 修复项 | 修复方式 |
|------|-------|---------|
| S002 | rounds 字段类型 dict→list[dict]，新增 messages_context 字段 | 更新 spec 契约 |
| S003 | HTTP 端点路径 /agent/multi-agent/chat→/multi-agent/execute | 更新 spec 契约 |
| S004 | serve_http(port) / serve_ws(port) 便捷方法缺失 | 补全代码实现 |
| S004 | /eval/chat 和 /eval/health 端点缺失 | 补全代码实现 |
| S005 | 三个 ABC 方法签名与实际实现不符 | 更新 spec 契约匹配实际 |
| README | S001 文件路径不存在 | 从清单中移除 |
| 全部 | 测试目录分工不明确 | 更新 AGENTS.md §3 说明 tests/ vs test/ 分工 |

### 待对账问题

| 问题 | 关联 Spec | 说明 |
|------|----------|------|
| I001 费用追踪静默异常 | S002 | 不违反契约，但影响可观测性 |
| I002 会话存储静默异常 | S005 | 不违反契约，但影响可靠性 |
| I009 LLM 解析降级不透明 | S002 | 不违反契约，但影响调试 |
| I013 后端切换响应格式差异 | S005 | 可能违反契约，需验证 |
| I014 chat() 返回值字段扩展 | S002 | 可能影响旧客户端，需标注 |

---

## 快速对账命令

```bash
# 1. 运行全部测试（tests/ 和 test/ 两个目录）
python -m pytest tests/ test/ -v

# 2. 检查 spec 状态
# 手动检查 spec/README.md 中的状态清单

# 3. 验证实现锚点（示例）
python -c "from src.agent.react_loop import ReActLoop; print('S002 OK')"
python -c "from src.multi_agent.orchestrator import OrchestratorEngine; print('S003 OK')"
python -c "from src.mcp.server.server import MCPServer; print('S004 OK')"
python -c "from src.memory.session_stores.base import SessionStoreBackend; print('S005 OK')"

# 4. 验证 S004 新增便捷方法和端点
python -c "from src.mcp.server.server import MCPServer; s = MCPServer(); assert hasattr(s, 'serve_http'); assert hasattr(s, 'serve_ws'); print('S004 serve_http/serve_ws OK')"
python -c "from src.api.routes.eval import eval_chat, eval_health; print('S004 /eval/chat + /eval/health OK')"
```
```
