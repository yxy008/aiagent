import re
from typing import Any

from src.tools.base import ToolDefinition


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"\b\w+\b", text.lower())
    stop_words = {"the", "a", "an", "is", "are", "was", "were", "be", "been",
                  "have", "has", "had", "do", "does", "did", "will", "would",
                  "could", "should", "to", "of", "in", "for", "on", "with",
                  "at", "by", "from", "it", "its", "this", "that", "these",
                  "those", "and", "but", "or", "not", "so", "if", "then"}
    return {w for w in words if w not in stop_words and len(w) > 2}


def _similarity(text_a: set[str], text_b: set[str]) -> float:
    if not text_a or not text_b:
        return 0.0
    intersection = text_a & text_b
    union = text_a | text_b
    return len(intersection) / len(union)


def _extract_numbers(text: str) -> list[float]:
    numbers = re.findall(r"\b\d+(?:\.\d+)?\b", text)
    return [float(n) for n in numbers]


async def check_consensus(
    claim: str,
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    if not claim or not claim.strip():
        return {"status": "error", "error": "No claim provided for verification"}
    if not sources:
        return {"status": "error", "error": "No sources provided for cross-reference"}

    claim_tokens = _tokenize(claim)
    claim_numbers = _extract_numbers(claim)

    supporting: list[dict[str, Any]] = []
    opposing: list[dict[str, Any]] = []
    all_caveats: list[str] = []

    for source in sources:
        source_text = source.get("text", "")
        source_tokens = _tokenize(source_text)
        source_numbers = _extract_numbers(source_text)
        sim = _similarity(claim_tokens, source_tokens)

        number_match = 0
        if claim_numbers and source_numbers:
            matches = sum(1 for cn in claim_numbers if any(
                abs(cn - sn) / max(abs(cn), 1) < 0.1 for sn in source_numbers
            ))
            number_match = matches / max(len(claim_numbers), 1)

        agreement = sim * 0.6 + number_match * 0.4

        neg_words = {"not", "no", "never", "incorrect", "false", "wrong",
                     "disagree", "contrary", "however", "but", "although",
                     "dispute", "debunked", "myth", "misleading"}
        has_negation = bool(source_tokens & neg_words)

        if agreement >= 0.3 and not has_negation:
            verdict = "supporting"
            supporting.append({
                "name": source.get("title", source.get("url", "Unknown")),
                "url": source.get("url", ""),
                "agreement_score": round(agreement, 3),
            })
        elif agreement >= 0.15:
            verdict = "neutral"
            supporting.append({
                "name": source.get("title", source.get("url", "Unknown")),
                "url": source.get("url", ""),
                "agreement_score": round(agreement, 3),
            })
        else:
            verdict = "opposing"
            opposing.append({
                "name": source.get("title", source.get("url", "Unknown")),
                "url": source.get("url", ""),
                "agreement_score": round(agreement, 3),
            })

        caveat_patterns = [
            r"(?:however|although|but|yet|despite|while|note that|caveat|uncertain|may not|might not)\s[^.]+\.",
            r"(?:limitation|uncertainty|caution|warning)[^.]+\.",
        ]
        for pat in caveat_patterns:
            found = re.findall(pat, source_text, re.IGNORECASE)
            for f in found:
                all_caveats.append(f.strip()[:200])

    total = len(supporting) + len(opposing)
    if total == 0:
        return {
            "status": "error",
            "error": "Could not analyze sources",
            "consensus_level": "none",
        }

    support_ratio = len(supporting) / total

    if support_ratio >= 0.8:
        level = "strong"
    elif support_ratio >= 0.6:
        level = "moderate"
    elif support_ratio >= 0.3:
        level = "weak"
    else:
        level = "none"

    if len(supporting) >= 2:
        agreed = "Claim is supported by the majority of sources"
    elif len(supporting) == 1:
        agreed = "Only one source supports this claim"
    else:
        agreed = "Claim lacks support from provided sources"

    return {
        "status": "success",
        "claim": claim,
        "consensus_level": level,
        "supporting_count": len(supporting),
        "opposing_count": len(opposing),
        "source_count": len(sources),
        "supporting": supporting,
        "opposing": opposing,
        "agreed_claim": agreed,
        "caveats": list(set(all_caveats))[:5],
    }


consensus_checker_tool = ToolDefinition(
    name="consensus_checker",
    description="Cross-check a claim against multiple sources to determine consensus level. Uses token overlap and numerical agreement analysis. Use when verifying factual claims across different sources.",
    parameters={
        "type": "object",
        "properties": {
            "claim": {
                "type": "string",
                "description": "The claim to verify",
            },
            "sources": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "Source text content"},
                        "title": {"type": "string", "description": "Source title/name"},
                        "url": {"type": "string", "description": "Source URL"},
                    },
                },
                "description": "List of source texts to cross-reference against the claim",
            },
        },
        "required": ["claim", "sources"],
    },
    handler=check_consensus,
    metadata={
        "category": "analysis",
        "display_name": "共识验证",
        "description_zh": "交叉检查多个来源的声明以确定共识水平，用于验证事实性声明",
        "category_zh": "分析",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 15000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": False,
        "sandbox_required": False,
        "risk_level": "low",
    },
)