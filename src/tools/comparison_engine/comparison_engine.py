import math
from typing import Any

from src.tools.base import ToolDefinition


_LOWER_BETTER_DIMENSIONS = {"cost", "price", "errors", "latency", "bugs", "defects", "downtime", "risk"}


def _is_lower_better(dimension: str) -> bool:
    return dimension.lower() in _LOWER_BETTER_DIMENSIONS


def _normalize(values: list[float], lower_is_better: bool = False) -> list[float]:
    if not values:
        return []
    min_v = min(values)
    max_v = max(values)
    if max_v == min_v:
        return [1.0] * len(values)
    if lower_is_better:
        return [(max_v - v) / (max_v - min_v) for v in values]
    return [(v - min_v) / (max_v - min_v) for v in values]


def _generate_insights(items: list[dict], dimension_scores: dict, rankings: list[dict]) -> list[str]:
    insights: list[str] = []
    if len(items) < 2:
        return insights

    top = rankings[0]["name"]
    bottom = rankings[-1]["name"]

    best_dims = []
    worst_dims = []
    for dim, scores in dimension_scores.items():
        if scores.get(top, 0) >= scores.get(bottom, 0):
            best_dims.append(dim)
        else:
            worst_dims.append(dim)

    if best_dims:
        insights.append(f"{top} leads in: {', '.join(best_dims[:3])}")
    if worst_dims:
        insights.append(f"{bottom} trails in: {', '.join(worst_dims[:3])}")

    return insights


async def compare_items(
    items: list[dict[str, Any]],
    dimensions: list[str],
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    if not items:
        return {"status": "error", "error": "No items provided for comparison", "rankings": []}
    if not dimensions:
        return {"status": "error", "error": "No dimensions provided for comparison", "rankings": []}
    if len(items) < 1:
        return {"status": "error", "error": "Need at least 1 item to compare", "rankings": []}

    if weights is None:
        weights = {d: 1.0 / len(dimensions) for d in dimensions}

    total_weight = sum(weights.get(d, 0) for d in dimensions)
    if total_weight == 0:
        weights = {d: 1.0 / len(dimensions) for d in dimensions}
    else:
        weights = {d: weights.get(d, 0) / total_weight for d in dimensions}

    dimension_scores: dict[str, dict[str, float]] = {}

    for dim in dimensions:
        raw_values = []
        for item in items:
            val = item.get(dim)
            if isinstance(val, (int, float)):
                raw_values.append(float(val))
            elif isinstance(val, str):
                try:
                    raw_values.append(float(val.replace(",", "").replace("$", "").replace("%", "")))
                except (ValueError, TypeError):
                    raw_values.append(0.0)
            else:
                raw_values.append(0.0)

        normalized = _normalize(raw_values, lower_is_better=_is_lower_better(dim))
        dimension_scores[dim] = {items[i]["name"]: normalized[i] for i in range(len(items))}

    final_scores: dict[str, float] = {}
    for item in items:
        name = item["name"]
        score = sum(
            weights.get(dim, 0) * dimension_scores[dim].get(name, 0)
            for dim in dimensions
        )
        final_scores[name] = round(score, 4)

    rankings = sorted(
        [{"name": name, "score": score} for name, score in final_scores.items()],
        key=lambda x: x["score"],
        reverse=True,
    )

    insights = _generate_insights(items, dimension_scores, rankings)

    return {
        "status": "success",
        "rankings": rankings,
        "dimension_scores": dimension_scores,
        "insights": insights,
        "item_count": len(items),
        "dimension_count": len(dimensions),
    }


comparison_engine_tool = ToolDefinition(
    name="comparison_engine",
    description="Compare multiple items across specified dimensions with weighted scoring. Returns ranked results with insights. Use when you have structured data about multiple entities and need systematic comparison.",
    parameters={
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {"type": "object"},
                "description": "List of items to compare. Each item must have a 'name' field and dimension values. E.g. [{'name': 'Apple', 'revenue': 383, 'profit': 97}, ...]",
            },
            "dimensions": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Dimensions to compare on. E.g. ['revenue', 'profit', 'growth']",
            },
            "weights": {
                "type": "object",
                "description": "Optional weight for each dimension for weighted ranking (default: equal weights)",
            },
        },
        "required": ["items", "dimensions"],
    },
    handler=compare_items,
    metadata={
        "category": "analysis",
        "display_name": "对比分析",
        "description_zh": "在指定维度上对比多个项目并加权评分，返回排名结果和洞察",
        "category_zh": "分析",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 8000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)