"""Tests for the tool registry."""

import pytest
from src.tools.registry import ToolRegistry
from src.tools.calculator.calculator import calculator_tool
from src.tools.search.web_search import web_search_tool


def test_register_tool():
    registry = ToolRegistry()
    registry.register(calculator_tool)
    assert registry.tool_count == 1
    assert registry.get("calculator") is calculator_tool


def test_register_duplicate_raises():
    registry = ToolRegistry()
    registry.register(calculator_tool)
    with pytest.raises(ValueError, match="already registered"):
        registry.register(calculator_tool)


def test_get_nonexistent():
    registry = ToolRegistry()
    assert registry.get("nonexistent") is None


def test_fuzzy_find():
    registry = ToolRegistry()
    registry.register(calculator_tool)
    result = registry.fuzzy_find("calculate")
    assert result is not None
    assert result.name == "calculator"


def test_fuzzy_find_no_match():
    registry = ToolRegistry()
    result = registry.fuzzy_find("completely_different")
    assert result is None


def test_list_names():
    registry = ToolRegistry()
    registry.register(calculator_tool)
    registry.register(web_search_tool)
    names = registry.list_names()
    assert "calculator" in names
    assert "web_search" in names


def test_to_openai_format():
    registry = ToolRegistry()
    registry.register(calculator_tool)
    tools = registry.to_openai_format()
    assert len(tools) == 1
    assert tools[0]["type"] == "function"
    assert tools[0]["function"]["name"] == "calculator"


def test_get_by_category():
    registry = ToolRegistry()
    registry.register(calculator_tool)
    registry.register(web_search_tool)
    compute = registry.get_by_category("compute")
    search = registry.get_by_category("search")
    assert len(compute) == 1
    assert compute[0].name == "calculator"
    assert len(search) == 1
    assert search[0].name == "web_search"
