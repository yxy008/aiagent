# S005 - 可插拔基础设施

| 字段 | 值 |
|------|-----|
| 状态 | implemented |
| 分类 | design |
| 创建日期 | 2026-02-20 |
| 实现日期 | 2026-03-05 |

## 契约

### 行为契约

所有基础设施后端遵循 ABC + 配置驱动模式，切换后端只需修改一个配置值：

1. **会话存储** — memory / Redis / MySQL
   - memory: 开发用，进程内字典
   - Redis: 生产用，TTL 过期
   - MySQL: 持久化存储

2. **向量存储** — memory / ChromaDB / Milvus
   - memory: 暴力余弦相似度
   - ChromaDB: 轻量级向量库
   - Milvus: 高性能向量库

3. **审计存储** — file / PostgreSQL
   - file: JSONL 追加写入
   - PostgreSQL: 异步写入

**降级策略**：连接失败时自动回退到内存/文件模式，Agent 始终可用。

### API 契约

```python
# 配置驱动切换
memory:
  short_term:
    store: memory | redis | mysql
  long_term:
    store: memory | chromadb | milvus

observability:
  audit:
    store: file | postgres

# ABC 抽象（实际实现签名）
class SessionStoreBackend(ABC):
    async def initialize() -> None
    async def get(session_id: str) -> dict[str, Any] | None
    async def set(session_id: str, data: dict[str, Any], ttl_seconds: int | None = None) -> None
    async def delete(session_id: str) -> bool
    async def exists(session_id: str) -> bool
    async def list_sessions(user_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]
    async def close() -> None

class VectorStore(ABC):
    async def initialize() -> None
    async def upsert(collection: str, ids: list[str], vectors: list[list[float]], metadata: list[dict[str, Any]]) -> None
    async def search(collection: str, query_vector: list[float], top_k: int = 5, filter_expr: str | None = None) -> list[dict[str, Any]]
    async def delete(collection: str, ids: list[str]) -> None
    async def close() -> None

class AuditStoreBackend(ABC):
    async def initialize() -> None
    async def write(event: dict[str, Any]) -> None
    async def write_batch(events: list[dict[str, Any]]) -> None
    async def query(filters: dict[str, Any] | None = None, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]
    async def close() -> None
```

## 验收标准

- [x] 会话存储三种后端均可正常工作
- [x] 向量存储三种后端均可正常工作
- [x] 审计存储两种后端均可正常工作
- [x] 配置切换无需改动代码
- [x] 连接失败自动回退到内存/文件模式
- [x] 测试文件：tests/unit/test_session_store.py + tests/unit/test_session_db_store.py（历史）+ test/test_infrastructure.py（TDD 验收测试）

## 实现锚点

| 文件 | 函数/类 | 说明 |
|------|---------|------|
| src/agent/runtime.py | AgentRuntime._init_infrastructure() | 基础设施初始化入口 |
| src/memory/session_stores/base.py | SessionStoreBackend | 会话存储 ABC |
| src/memory/session_stores/memory_store.py | InMemorySessionStore | 内存实现 |
| src/memory/session_stores/redis_store.py | RedisSessionStore | Redis 实现 |
| src/memory/session_stores/database_store.py | MySQLSessionStore | MySQL 实现 |
| src/memory/vector_stores/base.py | VectorStore | 向量存储 ABC |
| src/memory/vector_stores/memory_store.py | InMemoryVectorStore | 内存实现 |
| src/memory/vector_stores/chroma_store.py | ChromaVectorStore | ChromaDB 实现 |
| src/memory/vector_stores/milvus_store.py | MilvusVectorStore | Milvus 实现 |
| src/observability/audit_stores/base.py | AuditStoreBackend | 审计存储 ABC |
| src/observability/audit_stores/file_store.py | FileAuditStore | 文件实现 |
| src/observability/audit_stores/postgres_store.py | PostgresAuditStore | PostgreSQL 实现 |

## 兼容影响

- 影响范围：内部基础设施，不影响 API 层
- 迁移方案：配置值切换，无需代码改动
- 向后兼容：是
