# S011 - Session 后端序列化一致性

| 字段 | 值 |
|------|-----|
| 状态 | planned |
| 分类 | breaking |
| 创建日期 | 2026-06-08 |
| 实现日期 | |

## 契约

### 行为契约

确保不同会话存储后端（memory / Redis / MySQL）的序列化行为一致：

1. **统一序列化格式**：所有后端使用相同的 JSON 序列化策略
2. **字段完整性**：切换后端后 API 返回字段不丢失
3. **类型一致性**：日期/数值/null 值在不同后端间类型一致

### API 契约

```python
# 保证以下字段在所有后端中类型和格式一致
SessionState:
    session_id: str          # UUID 格式
    title: str | None        # None 而非空字符串
    messages: list[Message]  # 顺序一致
    created_at: float        # Unix 时间戳（秒）
    updated_at: float        # Unix 时间戳（秒）
    metrics: dict            # 数值类型一致（int vs float）
```

## 验收标准

- [ ] memory / Redis / MySQL 三种后端对同一 Session 的序列化结果一致
- [ ] 切换后端后 API 返回字段不丢失
- [ ] 日期字段统一为 Unix 时间戳
- [ ] None 值不被转为空字符串或空列表
- [ ] 有跨后端一致性测试

## 实现锚点

| 文件 | 函数/类 | 说明 |
|------|---------|------|
| src/memory/session_stores/base.py | SessionStoreBackend | ABC 需补充序列化规范 |
| src/memory/session_stores/memory_store.py | InMemorySessionStore | 无序列化，直接存对象 |
| src/memory/session_stores/redis_store.py | RedisSessionStore | JSON 序列化 |
| src/memory/session_stores/database_store.py | MySQLSessionStore | ORM 序列化 |

## 兼容影响

- 影响范围：API 返回值格式可能变化
- 迁移方案：已有 Redis/MySQL 数据需做格式迁移
- 向后兼容：否（breaking change）
