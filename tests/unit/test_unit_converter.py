import pytest
from src.tools.unit_converter.unit_converter import convert_unit


@pytest.mark.asyncio
async def test_convert_length_km_to_miles():
    result = await convert_unit(value=10, from_unit="km", to_unit="miles")
    assert result["status"] == "success"
    assert abs(result["result"] - 6.2137) < 1


@pytest.mark.asyncio
async def test_convert_temperature_celsius_to_fahrenheit():
    result = await convert_unit(value=28, from_unit="celsius", to_unit="fahrenheit")
    assert result["status"] == "success"
    assert abs(result["result"] - 82.4) < 1


@pytest.mark.asyncio
async def test_convert_temperature_fahrenheit_to_celsius():
    result = await convert_unit(value=32, from_unit="fahrenheit", to_unit="celsius")
    assert result["status"] == "success"
    assert abs(result["result"] - 0) < 0.1


@pytest.mark.asyncio
async def test_convert_weight_kg_to_lbs():
    result = await convert_unit(value=5, from_unit="kg", to_unit="lbs")
    assert result["status"] == "success"
    assert abs(result["result"] - 11.023) < 0.1


@pytest.mark.asyncio
async def test_convert_same_unit():
    result = await convert_unit(value=100, from_unit="meters", to_unit="meters")
    assert result["status"] == "success"
    assert result["result"] == 100


@pytest.mark.asyncio
async def test_convert_volume():
    result = await convert_unit(value=1, from_unit="liter", to_unit="ml")
    assert result["status"] == "success"
    assert abs(result["result"] - 1000) < 1


@pytest.mark.asyncio
async def test_convert_data_storage():
    result = await convert_unit(value=1, from_unit="GB", to_unit="MB")
    assert result["status"] == "success"
    assert abs(result["result"] - 1000) < 1


@pytest.mark.asyncio
async def test_convert_unknown_unit():
    result = await convert_unit(value=10, from_unit="xyz", to_unit="meters")
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_convert_returns_formatted():
    result = await convert_unit(value=25, from_unit="celsius", to_unit="fahrenheit")
    assert result["status"] == "success"
    assert "from" in result
    assert "to" in result
    assert "formula" in result


@pytest.mark.asyncio
async def test_convert_speed():
    result = await convert_unit(value=100, from_unit="kmh", to_unit="mph")
    assert result["status"] == "success"
    assert abs(result["result"] - 62.137) < 1


@pytest.mark.asyncio
async def test_convert_area():
    result = await convert_unit(value=1, from_unit="sqkm", to_unit="sqmiles")
    assert result["status"] == "success"