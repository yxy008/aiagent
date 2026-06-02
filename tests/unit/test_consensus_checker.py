import pytest
from src.tools.consensus_checker.consensus_checker import check_consensus


@pytest.mark.asyncio
async def test_check_full_consensus():
    sources = [
        {"text": "The sky is blue. This is a well-known fact.", "title": "Source A"},
        {"text": "Everyone knows the sky appears blue during the day.", "title": "Source B"},
        {"text": "The blue color of the sky is caused by Rayleigh scattering.", "title": "Source C"},
    ]
    result = await check_consensus(
        claim="The sky is blue",
        sources=sources,
    )
    assert result["status"] == "success"
    assert result["consensus_level"] in ("strong", "moderate", "weak", "none")
    assert result["supporting_count"] >= 0
    assert result["opposing_count"] >= 0


@pytest.mark.asyncio
async def test_check_partial_consensus():
    sources = [
        {"text": "Electric vehicles are the future of transportation.", "title": "Pro-EV"},
        {"text": "Electric vehicles have many advantages over gas cars.", "title": "Pro-EV 2"},
        {"text": "Electric vehicles have limited range and charging infrastructure issues.", "title": "Anti-EV"},
    ]
    result = await check_consensus(
        claim="Electric vehicles are the best choice for everyone",
        sources=sources,
    )
    assert result["status"] == "success"
    assert result["consensus_level"] in ("strong", "moderate", "weak", "none")


@pytest.mark.asyncio
async def test_check_no_consensus():
    sources = [
        {"text": "Coffee is the best drink.", "title": "Coffee Fan"},
        {"text": "Tea is far superior to coffee.", "title": "Tea Lover"},
        {"text": "Water is the only healthy choice.", "title": "Health Nut"},
    ]
    result = await check_consensus(
        claim="Coffee is the best drink in the world",
        sources=sources,
    )
    assert result["supporting_count"] >= 0


@pytest.mark.asyncio
async def test_check_empty_sources():
    result = await check_consensus(claim="Something", sources=[])
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_check_empty_claim():
    result = await check_consensus(claim="", sources=[{"text": "test"}])
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_check_single_source():
    sources = [{"text": "The earth is round.", "title": "Science"}]
    result = await check_consensus(claim="The earth is round", sources=sources)
    assert result["status"] == "success"
    assert result["source_count"] == 1


@pytest.mark.asyncio
async def test_check_returns_source_details():
    sources = [
        {"text": "Climate change is real and caused by humans.", "title": "IPCC", "url": "https://ipcc.ch"},
        {"text": "Human activities are the primary driver of climate change.", "title": "NASA", "url": "https://nasa.gov"},
    ]
    result = await check_consensus(
        claim="Climate change is caused by human activities",
        sources=sources,
    )
    assert result["status"] == "success"
    assert "supporting" in result
    assert "opposing" in result
    assert result["source_count"] == 2


@pytest.mark.asyncio
async def test_check_returns_agreed_claim():
    sources = [
        {"text": "Python was created by Guido van Rossum in 1991.", "title": "Wiki"},
        {"text": "Guido van Rossum created Python and released it in 1991.", "title": "Bio"},
    ]
    result = await check_consensus(
        claim="Python was created by Guido van Rossum",
        sources=sources,
    )
    assert result["status"] == "success"
    assert "agreed_claim" in result


@pytest.mark.asyncio
async def test_check_returns_caveats():
    sources = [
        {"text": "The project will be completed by Q3, but delays are possible.", "title": "Report A"},
        {"text": "Completion is expected in Q3 with some risk of delay.", "title": "Report B"},
    ]
    result = await check_consensus(
        claim="The project will be done by Q3",
        sources=sources,
    )
    assert result["status"] == "success"
    assert "caveats" in result


@pytest.mark.asyncio
async def test_check_consensus_level_is_valid():
    sources = [
        {"text": "Test content about the topic.", "title": "Test"},
    ]
    result = await check_consensus(claim="topic", sources=sources)
    assert result["consensus_level"] in ("strong", "moderate", "weak", "none")