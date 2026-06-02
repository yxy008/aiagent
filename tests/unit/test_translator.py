import pytest
from src.tools.translator.translator import translate_text


@pytest.mark.asyncio
async def test_translate_en_to_zh():
    result = await translate_text(text="Hello world", target_language="zh")
    assert result["status"] == "success"
    assert len(result["translated_text"]) > 0
    assert result["source_language"] == "en"
    assert result["target_language"] == "zh"


@pytest.mark.asyncio
async def test_translate_returns_original_on_same_lang():
    result = await translate_text(
        text="Hello world", target_language="en", source_language="en"
    )
    assert result["status"] == "success"
    assert "Hello" in result["translated_text"]


@pytest.mark.asyncio
async def test_translate_empty_text():
    result = await translate_text(text="")
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_translate_auto_detect_source():
    result = await translate_text(text="Bonjour le monde", target_language="en")
    assert result["status"] == "success"
    assert result["source_language"] in ("fr", "auto", "en")


@pytest.mark.asyncio
async def test_translate_short_text():
    result = await translate_text(text="Hi", target_language="zh")
    assert result["status"] == "success"
    assert len(result["translated_text"]) > 0


@pytest.mark.asyncio
async def test_translate_preserves_metadata():
    result = await translate_text(text="Good morning", target_language="zh")
    assert result["status"] == "success"
    assert "original_length" in result
    assert "translated_length" in result


@pytest.mark.asyncio
async def test_translate_default_target():
    result = await translate_text(text="Hello")
    assert result["status"] == "success"
    assert result["target_language"] == "zh"


@pytest.mark.asyncio
async def test_translate_with_whitespace():
    result = await translate_text(text="  Hello world!  ")
    assert result["status"] == "success"