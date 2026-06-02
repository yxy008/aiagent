"""可观测性端点 -- 提供费用统计和审计日志查询。

端点列表：
- GET /observability/costs: 获取费用统计
- GET /observability/audit: 查询审计日志
"""

from fastapi import APIRouter, Query

from src.observability.cost_tracker import get_cost_tracker
from src.observability.audit import get_audit_logger

router = APIRouter(prefix="/observability", tags=["Observability"])


@router.get("/costs")
async def get_costs():
    """获取费用统计。"""
    tracker = get_cost_tracker()
    return tracker.get_total_stats()


@router.get("/audit")
async def get_audit_logs(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """查询审计日志。"""
    audit = get_audit_logger()
    logs = await audit.query(limit=limit, offset=offset)
    return {"logs": logs, "count": len(logs)}
