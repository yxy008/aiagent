import pytest
from src.tools.comparison_engine.comparison_engine import compare_items


@pytest.mark.asyncio
async def test_compare_two_items():
    items = [
        {"name": "Product A", "price": 100, "rating": 4.5, "speed": 120},
        {"name": "Product B", "price": 150, "rating": 4.8, "speed": 140},
    ]
    result = await compare_items(
        items=items,
        dimensions=["price", "rating", "speed"],
    )
    assert result["status"] == "success"
    assert len(result["rankings"]) == 2
    assert result["rankings"][0]["name"] in ("Product A", "Product B")


@pytest.mark.asyncio
async def test_compare_with_weights():
    items = [
        {"name": "X", "a": 10, "b": 20},
        {"name": "Y", "a": 30, "b": 10},
    ]
    result = await compare_items(
        items=items,
        dimensions=["a", "b"],
        weights={"a": 0.8, "b": 0.2},
    )
    assert result["status"] == "success"
    assert result["rankings"][0]["name"] == "Y"


@pytest.mark.asyncio
async def test_compare_three_items():
    items = [
        {"name": "A", "score": 80, "cost": 200},
        {"name": "B", "score": 90, "cost": 250},
        {"name": "C", "score": 70, "cost": 150},
    ]
    result = await compare_items(items=items, dimensions=["score", "cost"])
    assert len(result["rankings"]) == 3
    assert "dimension_scores" in result


@pytest.mark.asyncio
async def test_compare_returns_insights():
    items = [
        {"name": "Fast", "speed": 100, "cost": 300},
        {"name": "Cheap", "speed": 50, "cost": 100},
    ]
    result = await compare_items(items=items, dimensions=["speed", "cost"])
    assert "insights" in result
    assert len(result["insights"]) > 0


@pytest.mark.asyncio
async def test_compare_single_item():
    items = [{"name": "Only", "x": 5}]
    result = await compare_items(items=items, dimensions=["x"])
    assert result["status"] == "success"
    assert len(result["rankings"]) == 1


@pytest.mark.asyncio
async def test_compare_empty_items():
    result = await compare_items(items=[], dimensions=["x"])
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_compare_missing_dimension():
    items = [
        {"name": "A", "x": 10},
        {"name": "B", "x": 20},
    ]
    result = await compare_items(items=items, dimensions=["x", "y"])
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_compare_higher_is_better():
    items = [
        {"name": "Good", "score": 95, "errors": 2},
        {"name": "Bad", "score": 60, "errors": 15},
    ]
    result = await compare_items(items=items, dimensions=["score", "errors"])
    assert result["status"] == "success"
    assert result["rankings"][0]["name"] == "Good"


@pytest.mark.asyncio
async def test_compare_string_values():
    items = [
        {"name": "A", "grade": "A", "pass": "yes"},
        {"name": "B", "grade": "C", "pass": "no"},
    ]
    result = await compare_items(items=items, dimensions=["grade", "pass"])
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_compare_returns_scores():
    items = [
        {"name": "P1", "metric": 100},
        {"name": "P2", "metric": 50},
    ]
    result = await compare_items(items=items, dimensions=["metric"])
    assert result["rankings"][0]["score"] > result["rankings"][1]["score"]