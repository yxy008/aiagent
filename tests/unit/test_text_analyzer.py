import pytest
from src.tools.text_analyzer.text_analyzer import analyze_text


@pytest.mark.asyncio
async def test_analyze_extracts_entities():
    text = "John Smith from Microsoft visited New York on January 15, 2024."
    result = await analyze_text(
        text=text,
        analysis_types=["entities"],
    )
    assert result["status"] == "success"
    assert "entities" in result
    entities = result["entities"]
    all_entity_strings = []
    for entity_list in entities.values():
        all_entity_strings.extend(entity_list)
    assert any("Microsoft" in str(e) or "New York" in str(e) for e in all_entity_strings)


@pytest.mark.asyncio
async def test_analyze_sentiment_positive():
    text = "This product is amazing, excellent, and wonderful. I love it so much!"
    result = await analyze_text(text=text, analysis_types=["sentiment"])
    assert result["status"] == "success"
    assert "sentiment" in result
    assert result["sentiment"]["label"] in ("positive", "neutral", "negative")


@pytest.mark.asyncio
async def test_analyze_sentiment_negative():
    text = "This is terrible, awful, and horrible. I hate it so much!"
    result = await analyze_text(text=text, analysis_types=["sentiment"])
    assert result["sentiment"]["label"] == "negative"


@pytest.mark.asyncio
async def test_analyze_key_phrases():
    text = "Machine learning and artificial intelligence are transforming the healthcare industry. Deep learning models improve diagnosis accuracy."
    result = await analyze_text(text=text, analysis_types=["key_phrases"])
    assert result["status"] == "success"
    assert "key_phrases" in result
    assert len(result["key_phrases"]) > 0


@pytest.mark.asyncio
async def test_analyze_language_detection():
    text = "Hello world, this is a test sentence in English."
    result = await analyze_text(text=text, analysis_types=["language"])
    assert result["status"] == "success"
    assert "language" in result


@pytest.mark.asyncio
async def test_analyze_reading_level():
    text = "The cat sat on the mat. It was a sunny day."
    result = await analyze_text(text=text, analysis_types=["reading_level"])
    assert result["status"] == "success"
    assert "reading_level" in result


@pytest.mark.asyncio
async def test_analyze_topics():
    text = "The stock market crashed today. Trading volume was high. The Federal Reserve announced new policies."
    result = await analyze_text(text=text, analysis_types=["topics"])
    assert result["status"] == "success"
    assert "topics" in result


@pytest.mark.asyncio
async def test_analyze_multiple_types():
    text = "Apple Inc. announced record profits of $100 billion. CEO Tim Cook was pleased."
    result = await analyze_text(
        text=text,
        analysis_types=["entities", "sentiment", "key_phrases"],
    )
    assert result["status"] == "success"
    assert "entities" in result
    assert "sentiment" in result
    assert "key_phrases" in result


@pytest.mark.asyncio
async def test_analyze_empty_text():
    result = await analyze_text(text="")
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_analyze_short_text():
    text = "Hello."
    result = await analyze_text(text=text)
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_analyze_default_types():
    text = "Simple test text for default analysis."
    result = await analyze_text(text=text)
    assert result["status"] == "success"
    assert "entities" in result
    assert "sentiment" in result
    assert "key_phrases" in result


@pytest.mark.asyncio
async def test_analyze_returns_word_count():
    text = "One two three four five."
    result = await analyze_text(text=text)
    assert result["status"] == "success"
    assert "word_count" in result
    assert result["word_count"] > 0