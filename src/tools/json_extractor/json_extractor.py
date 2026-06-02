import json
import re
from typing import Any

from src.tools.base import ToolDefinition


_EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
_URL_PATTERN = re.compile(r"https?://[^\s<>\"{}|\\^`\[\]]+")
_DATE_PATTERN = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_PRICE_PATTERN = re.compile(r"\$\s?[\d,]+(?:\.\d{2})?")
_PHONE_PATTERN = re.compile(
    r"(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}"
)
_NUMBER_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\s*(?:billion|million|thousand|%|USD|EUR|CNY|JPY)?\b", re.IGNORECASE)
_KEY_VALUE_PATTERN = re.compile(r"(\w[\w\s]*?)\s*[:：]\s*(.+?)(?:[,;.]|$)", re.UNICODE)


def _extract_by_types(text: str) -> dict[str, Any]:
    result: dict[str, Any] = {}

    emails = _EMAIL_PATTERN.findall(text)
    if emails:
        result["emails"] = list(set(emails))

    urls = _URL_PATTERN.findall(text)
    if urls:
        result["urls"] = list(set(urls))

    dates = _DATE_PATTERN.findall(text)
    if dates:
        result["dates"] = list(set(dates))

    prices = _PRICE_PATTERN.findall(text)
    if prices:
        result["prices"] = prices

    phones = _PHONE_PATTERN.findall(text)
    if phones:
        result["phone_numbers"] = list(set(phones))

    numbers = _NUMBER_PATTERN.findall(text)
    if numbers:
        result["numeric_values"] = numbers[:10]

    return result


def _extract_key_values(text: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    matches = _KEY_VALUE_PATTERN.findall(text)
    for key, value in matches:
        key = key.strip().lower().replace(" ", "_")
        value = value.strip()
        try:
            if value.replace(".", "").replace(",", "").isdigit():
                result[key] = float(value.replace(",", ""))
            else:
                result[key] = value
        except (ValueError, AttributeError):
            result[key] = value
    return result


def _fill_template(template: dict[str, Any], extracted: dict[str, Any]) -> tuple[dict[str, Any], int]:
    filled: dict[str, Any] = {}
    matched = 0

    for key, default_value in template.items():
        found = False
        for ek, ev in extracted.items():
            if key.lower() in ek.lower() or ek.lower() in key.lower():
                filled[key] = ev
                matched += 1
                found = True
                break
        if not found:
            filled[key] = default_value

    return filled, matched


async def extract_json(
    text: str,
    schema_description: str,
    output_template: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not text or not text.strip():
        return {
            "status": "error",
            "error": "No text provided for extraction",
            "data": {},
        }

    type_data = _extract_by_types(text)
    kv_data = _extract_key_values(text)

    merged: dict[str, Any] = {}
    merged.update(type_data)
    merged.update(kv_data)

    if output_template:
        data, matched = _fill_template(output_template, merged)
        confidence = min(matched / max(len(output_template), 1), 1.0)
    else:
        data = merged
        total_possible = max(len(merged), 1)
        filled_count = sum(1 for v in merged.values() if v)
        confidence = min(filled_count / total_possible, 1.0)

    try:
        data_str = json.dumps(data, ensure_ascii=False, default=str)
        json.loads(data_str)
    except (TypeError, ValueError):
        data = {k: str(v) for k, v in data.items()}

    return {
        "status": "success",
        "data": data,
        "confidence": round(confidence, 3),
    }


json_extractor_tool = ToolDefinition(
    name="json_extractor",
    description="Extract structured JSON data from unstructured text. Pulls out emails, URLs, dates, prices, key-value pairs, and numbers. Use when you need structured data from prose text for downstream tools like comparison_engine.",
    parameters={
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The unstructured text to extract from",
            },
            "schema_description": {
                "type": "string",
                "description": "Natural language description of what to extract (e.g. 'Extract company name, revenue, and profit as numbers')",
            },
            "output_template": {
                "type": "object",
                "description": "Optional JSON template with null/empty values as placeholder for the desired output structure",
            },
        },
        "required": ["text", "schema_description"],
    },
    handler=extract_json,
    metadata={
        "category": "data",
        "display_name": "JSON数据提取",
        "description_zh": "从非结构化文本中提取结构化JSON数据，包括邮箱、URL、日期、价格等",
        "category_zh": "数据",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 12000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)