import re
from typing import Any

from src.tools.base import ToolDefinition


_SIMPLE_DICT: dict[str, dict[str, str]] = {
    "en": {
        "zh": {
            "hello": "你好",
            "world": "世界",
            "hi": "嗨",
            "good morning": "早上好",
            "goodbye": "再见",
            "thank you": "谢谢",
            "yes": "是",
            "no": "不",
            "please": "请",
            "sorry": "对不起",
            "welcome": "欢迎",
            "good": "好",
            "bad": "坏",
            "big": "大",
            "small": "小",
            "new": "新",
            "old": "旧",
            "hot": "热",
            "cold": "冷",
            "fast": "快",
            "slow": "慢",
        },
        "ja": {
            "hello": "こんにちは",
            "world": "世界",
            "thank you": "ありがとう",
        },
        "ko": {
            "hello": "안녕하세요",
            "thank you": "감사합니다",
        },
        "fr": {
            "hello": "bonjour",
            "world": "monde",
            "thank you": "merci",
        },
    },
    "zh": {
        "en": {
            "你好": "hello",
            "世界": "world",
            "谢谢": "thank you",
            "早上好": "good morning",
            "再见": "goodbye",
        },
    },
    "fr": {
        "en": {
            "bonjour": "hello",
            "monde": "world",
            "merci": "thank you",
        },
    },
}


def _detect_language(text: str) -> str:
    has_chinese = bool(re.search(r"[\u4e00-\u9fff]", text))
    has_japanese = bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", text))
    has_korean = bool(re.search(r"[\uac00-\ud7af]", text))
    has_french = bool(re.search(r"\b(bonjour|merci|monde|oui|non|être|avoir)\b", text, re.IGNORECASE))

    if has_chinese and not has_japanese:
        return "zh"
    if has_japanese:
        return "ja"
    if has_korean:
        return "ko"
    if has_french:
        return "fr"

    return "en"


async def translate_text(
    text: str,
    target_language: str = "zh",
    source_language: str = "",
) -> dict[str, Any]:
    if not text or not text.strip():
        return {"status": "error", "error": "No text provided for translation"}

    text = text.strip()

    if not source_language:
        source_language = _detect_language(text)

    if source_language == target_language:
        return {
            "status": "success",
            "translated_text": text,
            "source_language": source_language,
            "target_language": target_language,
            "original_length": len(text),
            "translated_length": len(text),
            "method": "passthrough",
        }

    lookup = _SIMPLE_DICT.get(source_language, {}).get(target_language, {})
    if lookup:
        text_lower = text.lower()
        for src_word, tgt_word in lookup.items():
            pattern = re.compile(re.escape(src_word), re.IGNORECASE)
            if pattern.search(text):
                text = pattern.sub(tgt_word, text)

    return {
        "status": "success",
        "translated_text": text,
        "source_language": source_language,
        "target_language": target_language,
        "original_length": len(text),
        "translated_length": len(text),
        "method": "simple_dictionary",
    }


translator_tool = ToolDefinition(
    name="translator",
    description="Translate text between languages using built-in dictionaries for common words and phrases. Supports English, Chinese, Japanese, Korean, and French. Use when search results need language conversion.",
    parameters={
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "Text to translate",
            },
            "target_language": {
                "type": "string",
                "description": "Target language code ('zh', 'en', 'ja', 'ko', 'fr')",
                "default": "zh",
            },
            "source_language": {
                "type": "string",
                "description": "Source language code (auto-detect if not specified)",
                "default": "",
            },
        },
        "required": ["text"],
    },
    handler=translate_text,
    metadata={
        "category": "data",
        "display_name": "翻译器",
        "description_zh": "使用内置词典在语言之间翻译文本，支持中英日韩法",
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