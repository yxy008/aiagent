import pytest
from src.tools.summarizer.summarizer import summarize_text


@pytest.mark.asyncio
async def test_summarize_short_text():
    text = "The quick brown fox jumps over the lazy dog. This sentence adds more content for testing."
    result = await summarize_text(text=text, max_points=3, style="paragraph")
    assert result["status"] == "success"
    assert len(result["summary"]) > 0
    assert result["original_length"] == len(text)
    assert result["summary_length"] <= len(text)


@pytest.mark.asyncio
async def test_summarize_long_text():
    text = (
        "Artificial intelligence is transforming industries. "
        "Machine learning enables computers to learn from data. "
        "Deep learning uses neural networks with many layers. "
        "Natural language processing helps machines understand human language. "
        "Computer vision allows machines to interpret visual information. "
        "Reinforcement learning trains agents through reward signals. "
        "Generative AI creates new content from training data. "
        "AI ethics ensures responsible development of technology. "
    ) * 5
    result = await summarize_text(text=text, max_points=5)
    assert result["status"] == "success"
    assert len(result["points"]) <= 5
    assert result["num_extracted_points"] <= 5


@pytest.mark.asyncio
async def test_summarize_bullet_style():
    text = "Cats are great pets. They are independent and clean. Cats purr when happy."
    result = await summarize_text(text=text, max_points=2, style="bullet")
    assert result["status"] == "success"
    assert "style" in result
    assert result["style"] == "bullet"


@pytest.mark.asyncio
async def test_summarize_paragraph_style():
    text = "Cats are great pets. They are independent and clean. Cats purr when happy."
    result = await summarize_text(text=text, max_points=2, style="paragraph")
    assert result["status"] == "success"
    assert result["style"] == "paragraph"


@pytest.mark.asyncio
async def test_summarize_executive_style():
    text = (
        "Company XYZ achieved record revenue of $500M in Q3. "
        "Operating margin improved to 25%. Customer base grew 30% YoY. "
        "New product launch exceeded expectations with 50K pre-orders."
    )
    result = await summarize_text(text=text, max_points=3, style="executive")
    assert result["status"] == "success"
    assert result["style"] == "executive"


@pytest.mark.asyncio
async def test_summarize_with_focus():
    text = "The company revenue grew 20% to $100M. The CEO announced a new AI strategy."
    result = await summarize_text(text=text, max_points=2, focus="financial")
    assert result["status"] == "success"
    assert result["focus"] == "financial"


@pytest.mark.asyncio
async def test_summarize_empty_text():
    result = await summarize_text(text="  ")
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_summarize_single_sentence():
    text = "Hello world."
    result = await summarize_text(text=text, max_points=1)
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_summarize_max_points_boundary():
    text = "Sentence one. Sentence two. Sentence three. Sentence four. Sentence five."
    result = await summarize_text(text=text, max_points=10)
    assert result["status"] == "success"
    assert result["num_extracted_points"] <= 5


@pytest.mark.asyncio
async def test_summarize_max_points_clamped():
    text = "A. B. C. D. E. F."
    result = await summarize_text(text=text, max_points=1)
    assert result["status"] == "success"
    assert result["num_extracted_points"] <= 1


@pytest.mark.asyncio
async def test_summarize_compression_ratio():
    text = ("Long text content. " * 20 + "Important key insight. " * 5)
    result = await summarize_text(text=text, max_points=5)
    assert result["status"] == "success"
    assert result["compression_ratio"] > 0
    assert result["compression_ratio"] < 1.0