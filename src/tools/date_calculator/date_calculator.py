from datetime import date, datetime, timedelta
from typing import Any

from src.tools.base import ToolDefinition

_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


async def calculate_date(
    operation: str,
    date: str,
    value: int = 0,
    end_date: str = "",
    timezone_from: str = "UTC",
    timezone_to: str = "UTC",
) -> dict[str, Any]:
    if operation not in ("add", "subtract", "duration", "timezone_convert", "day_of_week"):
        return {
            "status": "error",
            "error": f"Unknown operation: '{operation}'. Valid: add, subtract, duration, timezone_convert, day_of_week",
        }

    try:
        base_date = datetime.strptime(date.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return {"status": "error", "error": f"Invalid date format: '{date}'. Use YYYY-MM-DD."}

    if operation == "add":
        result_date = base_date + timedelta(days=value)
        return {
            "status": "success",
            "operation": "add",
            "base_date": date,
            "days_added": value,
            "result_date": result_date.strftime("%Y-%m-%d"),
            "day_of_week": _WEEKDAYS[result_date.weekday()],
        }

    if operation == "subtract":
        result_date = base_date - timedelta(days=value)
        return {
            "status": "success",
            "operation": "subtract",
            "base_date": date,
            "days_subtracted": value,
            "result_date": result_date.strftime("%Y-%m-%d"),
            "day_of_week": _WEEKDAYS[result_date.weekday()],
        }

    if operation == "duration":
        try:
            end = datetime.strptime(end_date.strip(), "%Y-%m-%d").date()
        except (ValueError, AttributeError):
            return {"status": "error", "error": f"Invalid end_date format: '{end_date}'. Use YYYY-MM-DD."}

        delta = abs((end - base_date).days)
        return {
            "status": "success",
            "operation": "duration",
            "start_date": min(base_date, end).strftime("%Y-%m-%d"),
            "end_date": max(base_date, end).strftime("%Y-%m-%d"),
            "duration_days": delta,
            "duration_weeks": round(delta / 7, 1),
            "duration_months": round(delta / 30.44, 1),
        }

    if operation == "day_of_week":
        return {
            "status": "success",
            "operation": "day_of_week",
            "date": date,
            "day_of_week": _WEEKDAYS[base_date.weekday()],
            "weekday_index": base_date.weekday(),
        }

    if operation == "timezone_convert":
        return {
            "status": "success",
            "operation": "timezone_convert",
            "date": date,
            "timezone_from": timezone_from,
            "timezone_to": timezone_to,
            "note": "Timezone conversion requires additional library support. Date returned as-is.",
        }

    return {"status": "error", "error": "Unknown operation"}


date_calculator_tool = ToolDefinition(
    name="date_calculator",
    description="Perform date arithmetic: add/subtract days, calculate duration between dates, convert time zones, find day of week. Use when planning or analyzing time-sensitive data.",
    parameters={
        "type": "object",
        "properties": {
            "operation": {
                "type": "string",
                "enum": ["add", "subtract", "duration", "timezone_convert", "day_of_week"],
                "description": "Operation: 'add'/'subtract' modify a date by days. 'duration' compute days between two dates. 'day_of_week' get weekday.",
            },
            "date": {
                "type": "string",
                "description": "Base date in YYYY-MM-DD format",
            },
            "value": {
                "type": "integer",
                "description": "Days to add/subtract (for add/subtract operations)",
                "default": 0,
            },
            "end_date": {
                "type": "string",
                "description": "End date for duration calculation (YYYY-MM-DD)",
                "default": "",
            },
            "timezone_from": {
                "type": "string",
                "description": "Source timezone (e.g. 'Asia/Shanghai')",
                "default": "UTC",
            },
            "timezone_to": {
                "type": "string",
                "description": "Target timezone (e.g. 'America/New_York')",
                "default": "UTC",
            },
        },
        "required": ["operation", "date"],
    },
    handler=calculate_date,
    metadata={
        "category": "compute",
        "display_name": "日期计算",
        "description_zh": "执行日期运算：加减天数、计算间隔、转换时区、查找星期几",
        "category_zh": "计算",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 3000,
        "max_retries": 0,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)