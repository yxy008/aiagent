# S009 - 异常处理策略统一

| 字段 | 值 |
|------|-----|
| 状态 | planned |
| 分类 | design |
| 创建日期 | 2026-06-08 |
| 实现日期 | |

## 契约

### 行为契约

统一项目异常处理策略，消除所有 `except Exception: pass` 模式：

1. **关键路径**（会话保存、费用追踪、工具执行）— 异常记录到 errors 列表 + logger.warning()
2. **非关键路径**（审计、trace 上报、RLHF 捕获）— 至少 logger.warning()，不向上传播
3. **降级路径**（基础设施回退）— logger.warning() + 自动回退到内存/文件模式

### 分级规则

| 路径类型 | 异常处理 | 日志级别 | 用户感知 |
|---------|---------|---------|---------|
| 关键路径 | 记录 + 传播/降级 | WARNING/ERROR | 有错误提示 |
| 非关键路径 | 记录 + 吞掉 | WARNING | 无感知 |
| 降级路径 | 记录 + 回退 | WARNING | 无感知，但可查日志 |

## 验收标准

- [ ] 项目中无 `except Exception: pass` 无日志模式
- [ ] 所有 `except Exception` 至少有 `logger.warning()`
- [ ] 关键路径异常不静默吞掉
- [ ] 测试覆盖：异常场景有对应测试

## 实现锚点

| 文件 | 行号 | 当前问题 | 修复方式 |
|------|------|---------|---------|
| src/agent/react_loop.py | 154 | `except Exception: pass` | 加 logger.warning() |
| src/memory/session_store.py | 71,102,320,381,402 | 多处静默吞异常 | 加 logger.warning() |
| src/memory/vector_stores/milvus_store.py | 240 | 删除失败静默忽略 | 加 logger.warning() |
| src/multimodal/image_handler.py | 167,169 | PIL 异常被吞 | 加 logger.warning() + 返回错误信息 |
| src/llm/response_parser.py | 267,275 | 解析降级不透明 | 加 logger.info() 标注降级策略 |
| src/sandbox/process_sandbox.py | 81 | Windows 跳过资源限制 | 加 logger.warning() |

## 兼容影响

- 影响范围：内部异常处理，不影响 API 契约
- 迁移方案：不适用
- 向后兼容：是
