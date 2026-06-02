"""Tests for the calculator tool."""

import pytest
from src.tools.calculator.calculator import evaluate


@pytest.mark.asyncio
async def test_basic_arithmetic():
    result = await evaluate("2 + 3 * 4")
    assert result["result"] == 14


@pytest.mark.asyncio
async def test_sqrt():
    result = await evaluate("sqrt(144)")
    assert result["result"] == 12


@pytest.mark.asyncio
async def test_trig():
    result = await evaluate("sin(pi / 2)")
    assert abs(result["result"] - 1.0) < 1e-6


@pytest.mark.asyncio
async def test_constants():
    result = await evaluate("pi")
    assert abs(result["result"] - 3.141592653589793) < 1e-6


@pytest.mark.asyncio
async def test_dangerous_import():
    result = await evaluate("__import__('os').system('dir')")
    assert result["result"] is None
    assert "error" in result


@pytest.mark.asyncio
async def test_dangerous_eval():
    result = await evaluate("eval('1+1')")
    assert result["result"] is None
    assert "error" in result


@pytest.mark.asyncio
async def test_dangerous_open():
    result = await evaluate("open('/etc/passwd')")
    assert result["result"] is None
    assert "error" in result


@pytest.mark.asyncio
async def test_unknown_function():
    result = await evaluate("foo(42)")
    assert result["result"] is None
    assert "error" in result


@pytest.mark.asyncio
async def test_division_by_zero():
    result = await evaluate("1/0")
    assert result["result"] is None
    assert "error" in result
