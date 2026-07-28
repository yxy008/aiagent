# S006 - Prompt Cache 跨 LLM 服务商统一缓存

| 字段 | 值 |
|------|-----|
| 状态 | governance |
| 分类 | design |
| 创建日期 | 2026-06-08 |
| 实现日期 | |

## 背景

当前项目无跨 LLM 调用的 Prompt 缓存层。相同/相似的 prompt 在不同会话中重复发送给 LLM，造成：
- Token 消耗浪费
- 延迟增加
- 成本上升

## 初步设想

在 LLM Provider 层和 ReAct 循环之间增加 Prompt Cache 层：
- 语义匹配：对相似 prompt 返回缓存结果
- 跨服务商：OpenAI 和 Anthropic 共享缓存
- 可配置：TTL / 相似度阈值 / 最大缓存条目

## 待确认问题

1. 缓存粒度：按完整 prompt 缓存 vs 按工具结果缓存？
2. 缓存失效：工具结果有实时性要求（如天气、股票），如何处理？
3. 与 rag_system 语义缓存的关系：是否复用同一套向量匹配逻辑？

## 讨论记录

（待补充）
