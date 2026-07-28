# AGENTS.md - 项目协作治理规范

## 1. Issue 分类

所有 issue 必须标注以下分类标签，缺一不可：

| 标签 | 含义 | 处理流程 |
|------|------|---------|
| `bug` | 局部缺陷，不影响公共接口 | 直接修复，无需 spec |
| `design` | 设计变更，行为与现有 spec 不一致 | 先更新 spec 状态为 `planned`，再实现 |
| `breaking` | 公共接口或兼容性影响 | 必须先写 spec，经 review 后才能动代码 |
| `root-cause` | 多 issue 同一根因 | 关联子 issue，在根因 issue 上统一处理 |

### 分类决策树

```
这个 issue 是否改变了对外行为或接口？
  ├─ 否 → 是否是代码缺陷？
  │    ├─ 是 → bug
  │    └─ 否 → design（行为优化/重构）
  └─ 是 → 是否影响已有 API / 配置 / 数据格式？
       ├─ 是 → breaking
       └─ 否 → design
是否有多个 issue 表现不同但原因相同？
  └─ 是 → 在根因 issue 上标 root-cause，子 issue 关联
```

## 2. 分支命名

| 分支类型 | 命名格式 | 示例 |
|---------|---------|------|
| bug 修复 | `fix/<issue-id>-<简述>` | `fix/42-session-ttl-overflow` |
| 设计变更 | `feat/<spec-id>-<简述>` | `feat/S003-hybrid-search` |
| breaking 变更 | `breaking/<spec-id>-<简述>` | `breaking/S005-api-v2-session` |
| 根因修复 | `rootfix/<issue-id>-<简述>` | `rootfix/37-llm-timeout-chain` |
| spec 文档 | `spec/<spec-id>-<简述>` | `spec/S006-rlhf-export` |

规则：
- 分支必须关联 issue 或 spec-id
- 主分支 `main` 禁止直接 push
- 合并必须通过 PR

## 3. 测试要求

| Issue 分类 | 测试要求 |
|-----------|---------|
| `bug` | 必须有回归测试（先写失败用例，再修复） |
| `design` | 必须有正向用例 + 边界用例 |
| `breaking` | 必须有兼容性测试（旧接口行为 + 新接口行为） |
| `root-cause` | 每个子 issue 各自的测试 + 根因验证测试 |

测试文件统一放在 `tests/` 或 `test/` 目录下，命名格式：`test_<模块>_<场景>.py`

**目录分工**：
- `tests/unit/` — 历史单元测试（按模块组织的细粒度测试，如 test_react_loop.py / test_mcp.py 等）
- `test/` — TDD 新增测试（按 spec 驱动开发的验收级测试，如 test_orchestrator.py / test_task_graph.py 等）

两个目录的测试都会被 pytest 自动发现，禁止在两个目录创建同名测试文件。

运行命令：
```bash
python -m pytest tests/ test/ -v
```

## 4. Spec 对账规则

### 4.1 何时需要 spec

- 任何 `design` 或 `breaking` 类 issue，必须先有 spec
- `bug` 类 issue 不需要 spec，但修复后需验证不违反现有 spec

### 4.2 Spec 状态流转

```
governance → planned → implemented → archived
                ↑           │
                └─── 回退 ───┘  (实现与 spec 不一致时回退)
```

| 状态 | 含义 | 可执行操作 |
|------|------|-----------|
| `governance` | 治理提案，尚未确认 | 评审 → 转为 `planned` 或删除 |
| `planned` | 已确认，待实现 | 编码实现 → 转为 `implemented` |
| `implemented` | 已实现，代码与 spec 一致 | 归档 → 转为 `archived` |
| `archived` | 历史记录，不再活跃 | 仅查阅 |

### 4.3 对账时机

1. **PR 创建时** — 检查 PR 涉及的 spec 状态是否为 `planned`
2. **PR 合并前** — 检查实现与 spec 契约是否一致
3. **版本发布前** — 全量对账，所有 `implemented` 的 spec 必须有对应测试通过

### 4.4 对账检查项

- [ ] spec 中声明的 API 契约与代码实现一致
- [ ] spec 中的验收标准全部有对应测试
- [ ] spec 中标注的兼容影响已在代码中处理
- [ ] spec 的实现锚点（文件路径 + 函数名）与实际代码位置一致
- [ ] 无 `implemented` 状态的 spec 缺少测试

## 5. 完成定义 (Definition of Done)

一个 issue / PR 视为完成，必须同时满足：

1. **代码完成** — 实现与 spec 契约一致（或 bug 已修复）
2. **测试通过** — 所有相关测试绿色，覆盖率不降低
3. **Spec 对账** — spec 状态已更新为 `implemented`（bug 除外）
4. **无兼容破坏** — 如有 breaking change，已在 spec 中标注迁移方案
5. **日志可追踪** — 关键节点有 `[TRACE]` 日志（与项目已有风格一致）
6. **Review 通过** — 至少一人 code review 通过

### 不满足完成定义的处理

| 缺失项 | 处理 |
|-------|------|
| 测试未通过 | PR 不可合并 |
| Spec 未更新 | PR 标记 `spec-mismatch`，阻塞合并 |
| 兼容破坏未标注 | PR 标记 `breaking-unlisted`，阻塞合并 |
