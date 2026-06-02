import re
from collections import Counter
from typing import Any

from src.tools.base import ToolDefinition


_STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "can", "shall", "to", "of", "in", "for",
    "on", "with", "at", "by", "from", "as", "into", "through", "during",
    "before", "after", "above", "below", "between", "and", "but", "or",
    "nor", "not", "so", "yet", "both", "either", "neither", "each",
    "every", "all", "any", "few", "more", "most", "other", "some",
    "such", "no", "only", "own", "same", "than", "too", "very", "just",
    "it", "its", "he", "she", "they", "them", "their", "his", "her",
    "this", "that", "these", "those", "which", "who", "whom", "what",
    "when", "where", "why", "how", "also", "if", "then", "else",
}


def _score_sentences(sentences: list[str]) -> list[tuple[str, float]]:
    word_freq: Counter = Counter()
    for sentence in sentences:
        words = re.findall(r"\b\w+\b", sentence.lower())
        word_freq.update(w for w in words if w not in _STOP_WORDS and len(w) > 1)

    if not word_freq:
        return [(s, 1.0) for s in sentences]

    max_freq = max(word_freq.values())

    scores: list[tuple[str, float]] = []
    for sentence in sentences:
        words = re.findall(r"\b\w+\b", sentence.lower())
        score = sum(word_freq.get(w, 0) for w in words if w not in _STOP_WORDS)
        score = score / max(len(words), 1)
        scores.append((sentence, score))

    return scores


def _split_sentences(text: str) -> list[str]:
    raw = re.split(r"(?<=[.!?])\s+", text)
    return [s.strip() for s in raw if len(s.strip()) > 5]


async def summarize_text(
    text: str,
    max_points: int = 5,
    style: str = "bullet",
    focus: str = "general",
) -> dict[str, Any]:
    if not text or not text.strip():
        return {
            "status": "error",
            "error": "No text provided for summarization",
            "summary": "",
            "points": [],
            "num_extracted_points": 0,
            "style": style,
            "focus": focus,
            "original_length": 0,
            "summary_length": 0,
            "compression_ratio": 0,
        }

    max_points = max(1, min(max_points, 10))
    sentences = _split_sentences(text)

    if not sentences:
        sentences = [text.strip()]

    scored = _score_sentences(sentences)
    scored.sort(key=lambda x: x[1], reverse=True)
    top = scored[:max_points]
    top.sort(key=lambda x: sentences.index(x[0]))

    points = [s[0] for s in top]
    num_points = len(points)

    if style == "bullet":
        summary = "\n".join(f"- {p}" for p in points)
    elif style == "executive":
        if len(points) >= 3:
            summary = f"**Key Findings:**\n\n" + "\n\n".join(
                f"{i + 1}. {p}" for i, p in enumerate(points)
            )
        else:
            summary = "\n".join(f"{i + 1}. {p}" for i, p in enumerate(points))
    else:
        summary = " ".join(points)

    return {
        "status": "success",
        "summary": summary,
        "points": points,
        "num_extracted_points": num_points,
        "style": style,
        "focus": focus,
        "original_length": len(text),
        "summary_length": len(summary),
        "compression_ratio": round(len(summary) / max(len(text), 1), 4),
    }


summarizer_tool = ToolDefinition(
    name="summarizer",
    description="Summarize long text into concise key points using extractive sentence scoring. Use when you need to condense search results, article content, or multi-tool outputs into digestible summaries.",
    parameters={
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The text to summarize",
            },
            "max_points": {
                "type": "integer",
                "description": "Maximum number of key points (default 5, range 1-10)",
                "default": 5,
            },
            "style": {
                "type": "string",
                "enum": ["bullet", "paragraph", "executive"],
                "description": "Summary style: bullet points, single paragraph, or executive summary",
                "default": "bullet",
            },
            "focus": {
                "type": "string",
                "description": "Optional focus area (e.g. financial, technical, general)",
                "default": "general",
            },
        },
        "required": ["text"],
    },
    handler=summarize_text,
    metadata={
        "category": "analysis",
        "display_name": "文本摘要",
        "description_zh": "将长文本摘要为简洁要点，使用抽取式句子评分算法",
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