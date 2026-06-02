import re
from collections import Counter
from typing import Any

from src.tools.base import ToolDefinition


_POSITIVE_WORDS = {
    "good", "great", "excellent", "amazing", "wonderful", "fantastic", "love",
    "best", "outstanding", "superb", "brilliant", "happy", "pleased", "beautiful",
    "perfect", "impressive", "innovative", "efficient", "reliable", "robust",
    "record", "profit", "growth", "success", "improved", "positive", "beneficial",
}
_NEGATIVE_WORDS = {
    "bad", "terrible", "awful", "horrible", "worst", "poor", "hate", "disappointed",
    "ugly", "broken", "failed", "failure", "loss", "crash", "critical", "dangerous",
    "negative", "worried", "concern", "problem", "issue", "defect", "error",
}


_ENTITY_PATTERNS = {
    "PERSON": re.compile(
        r"\b(?:Mr\.|Mrs\.|Ms\.|Dr\.|Prof\.)?\s?[A-Z][a-z]+(?:\s[A-Z][a-z]+)+\b"
    ),
    "ORG": re.compile(
        r"\b(?:[A-Z][a-z]*\s)?(?:Inc\.|Corp\.|LLC|Ltd\.|Company|Group|"
        r"Google|Microsoft|Apple|Amazon|Tesla|Meta|OpenAI|"
        r"NASA|WHO|UN|EU|FBI|CIA|FDA|NASA|IPCC)\b"
    ),
    "LOC": re.compile(
        r"\b(?:New York|London|Tokyo|Paris|Berlin|Beijing|Shanghai|"
        r"California|Texas|Florida|China|Japan|USA|UK|EU)\b"
    ),
    "DATE": re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4}|"
                       r"(?:January|February|March|April|May|June|July|"
                       r"August|September|October|November|December)\s\d{1,2},?\s\d{4})\b"),
    "MONEY": re.compile(r"\$\s?[\d,]+(?:\.\d{2})?\s?(?:billion|million|thousand|[BMK])?"),
    "PERCENT": re.compile(r"\d+(?:\.\d+)?\s?%"),
}

_KEYWORD_STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "can", "shall", "to", "of", "in", "for",
    "on", "with", "at", "by", "from", "as", "into", "through", "and",
    "but", "or", "nor", "not", "so", "it", "its", "he", "she", "they",
    "them", "their", "this", "that", "these", "those", "which", "who",
    "what", "when", "where", "why", "how", "also", "if", "then", "else",
    "very", "just", "only", "about", "more", "some", "such", "than",
}


_TOPIC_KEYWORDS = {
    "technology": {"software", "hardware", "AI", "machine learning", "cloud",
                   "data", "algorithm", "computer", "digital", "tech"},
    "finance": {"stock", "market", "revenue", "profit", "investment", "bank",
                "trading", "economy", "financial", "fund", "capital", "money"},
    "healthcare": {"health", "medical", "patient", "hospital", "doctor", "drug",
                   "disease", "treatment", "clinical", "therapy", "diagnosis"},
    "science": {"research", "study", "experiment", "theory", "physics", "chemistry",
                "biology", "scientific", "discovery", "laboratory"},
    "politics": {"government", "president", "election", "policy", "law", "vote",
                 "congress", "political", "democracy", "regulation"},
}


async def analyze_text(
    text: str,
    analysis_types: list[str] | None = None,
) -> dict[str, Any]:
    if not text or not text.strip():
        return {"status": "error", "error": "No text provided for analysis"}

    if analysis_types is None:
        analysis_types = ["entities", "sentiment", "key_phrases"]

    words = re.findall(r"\b\w+\b", text.lower())
    word_count = len(words)
    result: dict[str, Any] = {"status": "success", "word_count": word_count}

    if "entities" in analysis_types:
        entities: dict[str, list[str]] = {}
        for entity_type, pattern in _ENTITY_PATTERNS.items():
            matches = pattern.findall(text)
            if matches:
                entities[entity_type] = list(set(matches))
        result["entities"] = entities

    if "sentiment" in analysis_types:
        pos_count = sum(1 for w in words if w in _POSITIVE_WORDS)
        neg_count = sum(1 for w in words if w in _NEGATIVE_WORDS)
        if pos_count > neg_count:
            label = "positive"
        elif neg_count > pos_count:
            label = "negative"
        else:
            label = "neutral"
        result["sentiment"] = {
            "label": label,
            "score": round((pos_count - neg_count) / max(pos_count + neg_count, 1), 3),
            "positive_words": pos_count,
            "negative_words": neg_count,
        }

    if "key_phrases" in analysis_types:
        word_freq = Counter(w for w in words if w not in _KEYWORD_STOP_WORDS and len(w) > 3)
        bigrams = re.findall(r"\b\w+\s\w+\b", text.lower())
        bigram_freq = Counter(b for b in bigrams if all(
            w not in _KEYWORD_STOP_WORDS and len(w) > 2 for w in b.split()
        ))

        top_words = [w for w, _ in word_freq.most_common(5)]
        top_bigrams = [b for b, _ in bigram_freq.most_common(3)]
        result["key_phrases"] = top_words + top_bigrams

    if "language" in analysis_types:
        has_chinese = bool(re.search(r"[\u4e00-\u9fff]", text))
        has_japanese = bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", text))
        has_korean = bool(re.search(r"[\uac00-\ud7af]", text))
        if has_chinese:
            lang = "zh"
        elif has_japanese:
            lang = "ja"
        elif has_korean:
            lang = "ko"
        else:
            lang = "en"
        result["language"] = {"detected": lang}

    if "reading_level" in analysis_types:
        sentences = re.split(r"[.!?]+", text)
        sentences = [s.strip() for s in sentences if s.strip()]
        avg_words_per_sentence = word_count / max(len(sentences), 1)
        long_word_count = sum(1 for w in words if len(w) > 6)
        complex_ratio = long_word_count / max(word_count, 1)
        if avg_words_per_sentence < 10 and complex_ratio < 0.15:
            level = "basic"
        elif avg_words_per_sentence < 20 and complex_ratio < 0.25:
            level = "intermediate"
        else:
            level = "advanced"
        result["reading_level"] = {
            "level": level,
            "avg_words_per_sentence": round(avg_words_per_sentence, 1),
            "complex_word_ratio": round(complex_ratio, 3),
        }

    if "topics" in analysis_types:
        topics: dict[str, float] = {}
        for topic, keywords in _TOPIC_KEYWORDS.items():
            matches = sum(1 for w in words if w.lower() in keywords)
            if matches > 0:
                topics[topic] = round(matches / max(word_count, 1), 4)
        result["topics"] = dict(
            sorted(topics.items(), key=lambda x: x[1], reverse=True)[:3]
        )

    return result


text_analyzer_tool = ToolDefinition(
    name="text_analyzer",
    description="Analyze text to extract named entities, sentiment, key phrases, language, reading level, and topics. Use when you need to understand what entities (people, orgs, locations) are mentioned and the overall characteristics of a text.",
    parameters={
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "The text to analyze",
            },
            "analysis_types": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["entities", "sentiment", "key_phrases", "language", "reading_level", "topics"],
                },
                "description": "Types of analysis to perform. Default: ['entities', 'sentiment', 'key_phrases']",
            },
        },
        "required": ["text"],
    },
    handler=analyze_text,
    metadata={
        "category": "analysis",
        "display_name": "文本分析",
        "description_zh": "分析文本提取命名实体、情感、关键短语、语言、阅读水平和主题",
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