import pytest
from src.tools.reasoning_validator.reasoning_validator import validate_reasoning


@pytest.mark.asyncio
async def test_validate_valid_reasoning():
    result = await validate_reasoning(
        conclusion="Water freezes at 0 degrees Celsius under standard conditions",
        premises=[
            "Water freezing point is 0 degrees Celsius",
            "Standard atmospheric pressure is the reference condition",
            "Scientific consensus confirms water freezes at 0°C",
        ],
    )
    assert result["status"] == "success"
    assert result["valid"] is True


@pytest.mark.asyncio
async def test_validate_contradiction():
    result = await validate_reasoning(
        conclusion="It will rain tomorrow",
        premises=["The forecast shows zero percent chance of rain", "All models predict clear skies"],
    )
    assert result["status"] == "success"
    assert result["valid"] is False


@pytest.mark.asyncio
async def test_validate_missing_premises():
    result = await validate_reasoning(
        conclusion="This stock will double in value",
        premises=["The company has a good product"],
    )
    assert result["status"] == "success"
    assert result["valid"] is False


@pytest.mark.asyncio
async def test_validate_empty_conclusion():
    result = await validate_reasoning(conclusion="", premises=["fact"])
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_validate_empty_premises():
    result = await validate_reasoning(conclusion="claim", premises=[])
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_validate_returns_confidence():
    result = await validate_reasoning(
        conclusion="Water freezes at 0°C",
        premises=["Water freezing point is 0°C under standard pressure", "Standard conditions apply"],
    )
    assert result["status"] == "success"
    assert "confidence" in result
    assert 0 <= result["confidence"] <= 1.0


@pytest.mark.asyncio
async def test_validate_detects_fallacies():
    result = await validate_reasoning(
        conclusion="This medicine works",
        premises=["My grandmother took it and got better"],
        context="medical treatment",
    )
    assert result["status"] == "success"
    assert "fallacies" in result
    assert len(result["fallacies"]) > 0


@pytest.mark.asyncio
async def test_validate_with_context():
    result = await validate_reasoning(
        conclusion="The project will be on time",
        premises=["The team is working hard", "We have good tools"],
        context="software development",
    )
    assert result["status"] == "success"
    assert "context" in result


@pytest.mark.asyncio
async def test_validate_returns_warnings():
    result = await validate_reasoning(
        conclusion="This is definitely true",
        premises=["Someone said so"],
    )
    assert "warnings" in result


@pytest.mark.asyncio
async def test_validate_multiple_fallacies():
    result = await validate_reasoning(
        conclusion="We should ban all cars",
        premises=["Cars cause accidents", "My neighbor agrees with me", "If we ban cars, utopia follows"],
    )
    assert result["status"] == "success"
    assert "fallacies" in result