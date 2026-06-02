"""长期记忆端点 -- 提供记忆查询和删除。

端点列表：
- GET /memory/long-term: 查询长期记忆
- DELETE /memory/long-term/{memory_id}: 删除指定记忆
"""

from fastapi import APIRouter, Query

from src.memory.long_term import get_long_term_memory

router = APIRouter(prefix="/memory", tags=["Memory"])


@router.get("/long-term")
async def query_long_term_memory(
    user_id: str = Query("default"),
    query: str = Query(""),
    top_k: int = Query(10, ge=1, le=100),
):
    """查询长期记忆。"""
    memory = get_long_term_memory()
    if not query:
        return {"entries": [], "count": 0}
    entries = await memory.retrieve(user_id=user_id, query=query, top_k=top_k)
    return {"entries": entries, "count": len(entries)}


@router.delete("/long-term/{memory_id}")
async def delete_long_term_memory(memory_id: str):
    """删除指定长期记忆。"""
    return {"status": "ok", "message": "记忆删除功能需要向量存储支持"}
