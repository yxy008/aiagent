import pytest
from src.tools.date_calculator.date_calculator import calculate_date


@pytest.mark.asyncio
async def test_date_add_days():
    result = await calculate_date(operation="add", date="2025-01-01", value=10)
    assert result["status"] == "success"
    assert result["result_date"] == "2025-01-11"


@pytest.mark.asyncio
async def test_date_subtract_days():
    result = await calculate_date(operation="subtract", date="2025-01-15", value=5)
    assert result["status"] == "success"
    assert result["result_date"] == "2025-01-10"


@pytest.mark.asyncio
async def test_date_duration():
    result = await calculate_date(
        operation="duration", date="2025-01-01", end_date="2025-01-10"
    )
    assert result["status"] == "success"
    assert result["duration_days"] == 9


@pytest.mark.asyncio
async def test_date_day_of_week():
    result = await calculate_date(operation="day_of_week", date="2025-01-01")
    assert result["status"] == "success"
    assert "day_of_week" in result


@pytest.mark.asyncio
async def test_date_invalid_date():
    result = await calculate_date(operation="add", date="not-a-date", value=5)
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_date_invalid_operation():
    result = await calculate_date(operation="invalid_op", date="2025-01-01")
    assert result["status"] == "error"
    assert "error" in result


@pytest.mark.asyncio
async def test_date_duration_negative():
    result = await calculate_date(
        operation="duration", date="2025-06-01", end_date="2025-01-01"
    )
    assert result["status"] == "success"
    assert result["duration_days"] > 0


@pytest.mark.asyncio
async def test_date_add_leap_year():
    result = await calculate_date(operation="add", date="2024-02-28", value=1)
    assert result["status"] == "success"
    assert result["result_date"] == "2024-02-29"


@pytest.mark.asyncio
async def test_date_day_of_week_known():
    result = await calculate_date(operation="day_of_week", date="2025-01-01")
    assert result["day_of_week"] == "Wednesday"


@pytest.mark.asyncio
async def test_date_hundred_days():
    result = await calculate_date(operation="add", date="2025-01-01", value=100)
    assert result["status"] == "success"