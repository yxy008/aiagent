# S-ARCH-003 - 安全护栏与可观测性（Phase 6-8）

| 字段 | 值 |
|------|-----|
| 状态 | archived |
| 分类 | design |
| 创建日期 | 2026-02-01 |
| 实现日期 | 2026-02-15 |

## 归档说明

Phase 6-8 已完成，安全护栏 + 可观测性 + 审计 + 成本追踪 + 沙箱稳定运行。

## 原始内容

- 输入/输出安全护栏（提示注入检测、PII 扫描、关键词阻止、毒性检测）
- 结构化 JSON 日志 + Prometheus 指标 + OpenTelemetry 链路追踪
- 审计事件记录
- 成本追踪（按模型定价计算 Token 消耗）
- 速率限制（令牌桶算法）
- 沙箱执行（inline / 进程 / Docker 三级）

## 实现锚点

| 文件 | 说明 |
|------|------|
| src/safety/pipeline.py | 安全护栏管道 |
| src/safety/input_guards.py | 输入护栏 |
| src/safety/output_guards.py | 输出护栏 |
| src/observability/logger.py | 结构化日志 |
| src/observability/metrics.py | Prometheus 指标 |
| src/observability/tracer.py | OTel 链路追踪 |
| src/observability/audit.py | 审计日志 |
| src/observability/cost_tracker.py | 成本追踪 |
| src/api/middleware/rate_limit.py | 速率限制 |
| src/sandbox/manager.py | 沙箱管理器 |

## 归档原因

功能稳定，无后续变更计划。
