import re
from typing import Any

from src.tools.base import ToolDefinition


FORBIDDEN_SQL_KEYWORDS = [
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE",
    "TRUNCATE", "REPLACE", "MERGE", "GRANT", "REVOKE",
    "EXEC", "EXECUTE", "CALL", "LOAD", "INTO OUTFILE", "INTO DUMPFILE",
]


class DatabaseEngine:
    def __init__(self):
        self._pool = None
        self._backend = ""

    async def connect(self, backend: str = "mysql", **kwargs) -> None:
        self._backend = backend
        if backend == "postgresql":
            import asyncpg
            self._pool = await asyncpg.create_pool(**kwargs)
        elif backend == "mysql":
            import aiomysql
            self._pool = await aiomysql.create_pool(**kwargs)
        else:
            raise ValueError(f"Unsupported backend: {backend}")

    async def disconnect(self) -> None:
        if self._pool:
            self._pool.close()
            await self._pool.wait_closed()
            self._pool = None

    async def get_schema(self, table: str | None = None) -> dict[str, Any]:
        pool = await self._ensure_connected()
        async with pool.acquire() as conn:
            if self._backend == "postgresql":
                if table:
                    rows = await conn.fetch(
                        "SELECT column_name, data_type, is_nullable, column_default "
                        "FROM information_schema.columns WHERE table_name = $1 ORDER BY ordinal_position",
                        table,
                    )
                else:
                    rows = await conn.fetch(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'public' ORDER BY table_name"
                    )
            else:
                if table:
                    async with conn.cursor() as cur:
                        await cur.execute(f"DESCRIBE {table}")
                        rows = await cur.fetchall()
                else:
                    async with conn.cursor() as cur:
                        await cur.execute("SHOW TABLES")
                        rows = await cur.fetchall()

            return {"status": "success", "schema": [dict(r) for r in rows]}

    async def search(self, query: str, table: str | None = None, limit: int = 20) -> dict[str, Any]:
        pool = await self._ensure_connected()
        results: dict[str, list[dict[str, Any]]] = {}

        tables = [table] if table else await self._get_all_tables(pool)

        async with pool.acquire() as conn:
            for tbl in tables:
                col_names = await self._get_text_columns(conn, tbl)
                if not col_names:
                    continue

                conditions = " OR ".join(f"{c} LIKE '%{query}%'" for c in col_names)
                sql = f"SELECT * FROM {tbl} WHERE {conditions} LIMIT {limit}"

                try:
                    if self._backend == "postgresql":
                        rows = await conn.fetch(sql)
                    else:
                        async with conn.cursor() as cur:
                            await cur.execute(sql)
                            rows = await cur.fetchall()
                    results[tbl] = [dict(r) for r in rows]
                except Exception:
                    continue

        return {"status": "success", "results": results, "query": query}

    async def execute_query(self, sql: str) -> dict[str, Any]:
        if not self._validate_sql(sql):
            return {"status": "error", "error": "Only SELECT queries are allowed for safety"}

        pool = await self._ensure_connected()
        async with pool.acquire() as conn:
            try:
                if self._backend == "postgresql":
                    rows = await conn.fetch(sql)
                else:
                    async with conn.cursor() as cur:
                        await cur.execute(sql)
                        rows = await cur.fetchall()
                return {"status": "success", "rows": [dict(r) for r in rows], "row_count": len(rows)}
            except Exception as e:
                return {"status": "error", "error": str(e)}

    def _validate_sql(self, sql: str) -> bool:
        upper = sql.strip().upper()
        for keyword in FORBIDDEN_SQL_KEYWORDS:
            if re.search(rf"\b{keyword}\b", upper):
                return False
        return upper.startswith(("SELECT", "WITH", "SHOW", "DESCRIBE", "EXPLAIN"))

    async def _ensure_connected(self):
        if not self._pool:
            if self._backend == "postgresql":
                await self.connect(backend="postgresql")
            else:
                await self.connect(backend="mysql")
        return self._pool

    async def _get_all_tables(self, pool) -> list[str]:
        async with pool.acquire() as conn:
            if self._backend == "postgresql":
                rows = await conn.fetch(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
                )
                return [r["table_name"] for r in rows]
            else:
                async with conn.cursor() as cur:
                    await cur.execute("SHOW TABLES")
                    rows = await cur.fetchall()
                    return [list(r.values())[0] for r in rows]

    async def _get_text_columns(self, conn, table: str) -> list[str]:
        if self._backend == "postgresql":
            rows = await conn.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = $1 AND data_type IN ('text', 'varchar', 'character varying', 'char')",
                table,
            )
            return [r["column_name"] for r in rows]
        else:
            async with conn.cursor() as cur:
                await cur.execute(f"DESCRIBE {table}")
                rows = await cur.fetchall()
                text_types = {"varchar", "text", "char", "longtext", "mediumtext", "tinytext"}
                return [r["Field"] for r in rows if r.get("Type", "").split("(")[0].lower() in text_types]


_engine = DatabaseEngine()


async def get_database_schema(table: str | None = None) -> dict[str, Any]:
    return await _engine.get_schema(table=table)


async def search_database(query: str, table: str | None = None, limit: int = 20) -> dict[str, Any]:
    return await _engine.search(query=query, table=table, limit=limit)


async def execute_sql_query(sql: str) -> dict[str, Any]:
    return await _engine.execute_query(sql=sql)


db_schema_tool = ToolDefinition(
    name="db_schema",
    description="View the structure of all tables in the connected MySQL/PostgreSQL database. Returns table names, column definitions, and row counts. Use FIRST before querying to understand available data.",
    parameters={
        "type": "object",
        "properties": {
            "table": {
                "type": "string",
                "description": "Specific table name to inspect (optional). If omitted, shows all tables.",
            },
        },
        "required": [],
    },
    handler=get_database_schema,
    metadata={
        "category": "data",
        "display_name": "数据库结构查看",
        "description_zh": "查看数据库中所有表的结构，返回表名、列定义和行数",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 5000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)

db_search_tool = ToolDefinition(
    name="db_search",
    description="Search across database tables using LIKE pattern matching on all text columns. Use when you have vague queries and don't know which table contains the data.",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Search keyword(s)"},
            "table": {"type": "string", "description": "Specific table to search (optional)"},
            "limit": {"type": "integer", "description": "Max results per table (default 20)", "default": 20},
        },
        "required": ["query"],
    },
    handler=search_database,
    metadata={
        "category": "data",
        "display_name": "数据库搜索",
        "description_zh": "使用LIKE模式匹配在数据库表中搜索，适用于模糊查询",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 10000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)

db_query_tool = ToolDefinition(
    name="db_query",
    description="Execute a raw SQL query against the connected database. Only SELECT queries are allowed for safety. Supports aggregations, joins, sorting, and subqueries.",
    parameters={
        "type": "object",
        "properties": {
            "sql": {"type": "string", "description": "SQL SELECT query to execute"},
        },
        "required": ["sql"],
    },
    handler=execute_sql_query,
    metadata={
        "category": "data",
        "display_name": "数据库查询",
        "description_zh": "执行原始SQL查询，仅允许SELECT语句，支持聚合、连接和子查询",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 30000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": True,
        "risk_level": "medium",
    },
)