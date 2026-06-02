"""Shared test fixtures."""

import pytest
from src.tools.registry import ToolRegistry
from src.tools.calculator.calculator import calculator_tool
from src.tools.search.web_search import web_search_tool


@pytest.fixture
def tool_registry():
    registry = ToolRegistry()
    registry.register(calculator_tool)
    return registry


@pytest.fixture
def tool_registry_with_search():
    registry = ToolRegistry()
    registry.register(calculator_tool)
    registry.register(web_search_tool)
    return registry
