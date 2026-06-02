import re
from typing import Any

from src.tools.base import ToolDefinition


_ANECDOTAL_PATTERNS = [
    r"\bmy\s+(?:friend|mom|dad|sister|brother|uncle|aunt|cousin|neighbor|grandmother|grandfather)\b",
    r"\bI\s+(?:personally\s+)?(?:know|knew|saw|heard|experienced)\b",
    r"\b(?:someone|somebody)\s+(?:I\s+know|told\s+me)\b",
]

_SLIPPERY_SLOPE_PATTERNS = [
    r"\bif\s+we\s+(?:allow|let|start)\b.+\b(?:then|next\s+thing|soon)\b.+\b(?:will|would|going\s+to)\b",
    r"\b(?:inevitably|eventually|ultimately)\s+lead\s+to\b",
]

_FALSE_DICHOTOMY_PATTERNS = [
    r"\b(?:either|you're)\s+(?:with\s+us|for\s+us).+(?:or|against)\b",
    r"\b(?:only|just)\s+(?:two|2)\s+(?:options|choices|ways)\b",
]

_AD_HOMINEM_PATTERNS = [
    r"\b(?:stupid|idiot|fool|moron|dumb|ignorant)\b",
]

_APPEAL_TO_AUTHORITY_PATTERNS = [
    r"\b(?:experts?\s+say|scientists?\s+agree|doctors?\s+recommend|studies?\s+show)\b",
    r"\baccording\s+to\s+(?:experts?|scientists?|authorities?)\b",
]

_WEAK_EVIDENCE_PATTERNS = [
    r"\b(?:probably|maybe|perhaps|possibly|might|could|seems?\s+like)\b",
    r"\b(?:I\s+think|I\s+believe|in\s+my\s+opinion|I\s+feel)\b",
]

_OVERGENERALIZATION_PATTERNS = [
    r"\b(?:always|never|everyone|nobody|everybody|all|none|everything|nothing)\b",
]

_CIRCULAR_REASONING_PATTERNS = [
    r"\b(?:because\s+(?:it|they|he|she)\s+(?:is|are|was|were))\s+\1\b",
]


def _detect_fallacies(conclusion: str, premises: list[str]) -> list[dict[str, Any]]:
    fallacies: list[dict[str, Any]] = []
    all_text = conclusion + " " + " ".join(premises)

    patterns = [
        (_ANECDOTAL_PATTERNS, "anecdotal", "Relies on personal anecdotes rather than systematic evidence"),
        (_SLIPPERY_SLOPE_PATTERNS, "slippery_slope", "Assumes a chain of events without evidence for each link"),
        (_FALSE_DICHOTOMY_PATTERNS, "false_dichotomy", "Presents only two options when more exist"),
        (_AD_HOMINEM_PATTERNS, "ad_hominem", "Attacks the person rather than the argument"),
        (_OVERGENERALIZATION_PATTERNS, "overgeneralization", "Uses absolute terms (always, never, everyone)"),
        (_WEAK_EVIDENCE_PATTERNS, "weak_evidence", "Uses hedging language indicating low confidence"),
    ]

    for pat_list, name, desc in patterns:
        for pat in pat_list:
            if re.search(pat, all_text, re.IGNORECASE):
                fallacies.append({"type": name, "description": desc})
                break

    if len(premises) == 1:
        fallacies.append({
            "type": "insufficient_premises",
            "description": "Only one premise provided; multiple premises needed for strong reasoning",
        })

    return fallacies


def _calculate_support(conclusion: str, premises: list[str]) -> float:
    conc_words = set(re.findall(r"\b\w+\b", conclusion.lower()))
    prem_words = set()
    for p in premises:
        prem_words.update(re.findall(r"\b\w+\b", p.lower()))

    stop_words = {"the", "a", "an", "is", "are", "was", "were", "be", "been",
                  "have", "has", "had", "to", "of", "in", "for", "on", "with",
                  "at", "by", "from", "and", "but", "or", "not", "it", "this",
                  "that", "if", "then", "will", "would", "could", "should"}

    conc_key = conc_words - stop_words
    prem_key = prem_words - stop_words

    if not conc_key:
        return 0.0

    overlap = len(conc_key & prem_key)
    return min(overlap / len(conc_key), 1.0)


async def validate_reasoning(
    conclusion: str,
    premises: list[str],
    context: str = "",
) -> dict[str, Any]:
    if not conclusion or not conclusion.strip():
        return {"status": "error", "error": "No conclusion provided"}
    if not premises:
        return {"status": "error", "error": "No premises provided; cannot validate reasoning"}

    fallacies = _detect_fallacies(conclusion, premises)
    support_score = _calculate_support(conclusion, premises)

    valid = len(fallacies) == 0 and support_score >= 0.3

    confidence = round(support_score * (1.0 - len(fallacies) * 0.15), 3)
    confidence = max(0.0, min(confidence, 1.0))

    warnings: list[str] = []
    if support_score < 0.3:
        warnings.append("Low semantic overlap between premises and conclusion")
    if len(premises) < 2:
        warnings.append("Insufficient number of supporting premises")
    if len(fallacies) > 0:
        warnings.append(f"Detected {len(fallacies)} potential logical fallacies")

    return {
        "status": "success",
        "valid": valid,
        "confidence": confidence,
        "fallacies": fallacies,
        "warnings": warnings,
        "premise_count": len(premises),
        "support_overlap": round(support_score, 3),
        "context": context,
    }


reasoning_validator_tool = ToolDefinition(
    name="reasoning_validator",
    description="Validate a chain of reasoning or conclusion. Checks for logical fallacies, insufficient premises, weak evidence, and overgeneralization. Use as the final quality check in multi-tool analysis.",
    parameters={
        "type": "object",
        "properties": {
            "conclusion": {
                "type": "string",
                "description": "The conclusion or claim being validated",
            },
            "premises": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Supporting premises/facts that led to the conclusion",
            },
            "context": {
                "type": "string",
                "description": "Additional context about the reasoning domain",
                "default": "",
            },
        },
        "required": ["conclusion", "premises"],
    },
    handler=validate_reasoning,
    metadata={
        "category": "analysis",
        "display_name": "推理验证",
        "description_zh": "验证推理链或结论，检查逻辑谬误、前提不足、证据薄弱和过度泛化",
        "category_zh": "分析",
        "cost_estimate_usd": 0.0,
        "timeout_ms": 10000,
        "max_retries": 1,
        "requires_auth": False,
        "parallelizable": True,
        "sandbox_required": False,
        "risk_level": "low",
    },
)