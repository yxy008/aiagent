"""工具国际化测试 —— 验证 ToolDefinition 中文字段和 list_tools 返回值"""
import pytest
from src.tools.base import ToolDefinition
from src.api.schemas import ToolInfo


def _make_tool(**overrides) -> ToolDefinition:
    defaults = dict(
        name="test_tool",
        description="A test tool",
        parameters={"type": "object", "properties": {}},
        handler=lambda: None,
        metadata={
            "category": "test",
            "display_name": "测试工具",
            "description_zh": "一个测试工具",
            "category_zh": "测试",
        },
    )
    defaults.update(overrides)
    return ToolDefinition(**defaults)


class TestToolDefinitionI18n:
    """ToolDefinition 中文字段测试"""

    def test_metadata_has_i18n_fields(self):
        tool = _make_tool()
        assert tool.metadata["display_name"] == "测试工具"
        assert tool.metadata["description_zh"] == "一个测试工具"
        assert tool.metadata["category_zh"] == "测试"

    def test_i18n_fields_default_empty(self):
        tool = ToolDefinition(
            name="bare",
            description="bare tool",
            parameters={},
            handler=lambda: None,
        )
        assert tool.metadata.get("display_name", "") == ""
        assert tool.metadata.get("description_zh", "") == ""
        assert tool.metadata.get("category_zh", "") == ""

    def test_name_stays_english(self):
        tool = _make_tool(name="calculator")
        assert tool.name == "calculator"
        assert tool.metadata["display_name"] == "测试工具"


class TestToolInfoI18n:
    """ToolInfo Schema 中文字段测试"""

    def test_tool_info_has_i18n_fields(self):
        info = ToolInfo(
            name="calculator",
            description="Evaluate math expressions",
            parameters={},
            category="compute",
            display_name="数学计算器",
            description_zh="执行数学表达式运算",
            category_zh="计算",
        )
        assert info.display_name == "数学计算器"
        assert info.description_zh == "执行数学表达式运算"
        assert info.category_zh == "计算"

    def test_tool_info_i18n_defaults(self):
        info = ToolInfo(
            name="test",
            description="test",
            parameters={},
            category="test",
        )
        assert info.display_name == ""
        assert info.description_zh == ""
        assert info.category_zh == ""
