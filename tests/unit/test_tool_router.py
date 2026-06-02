"""工具路由器测试 — ToolRouter 基于意图的工具选择逻辑的单元测试。

测试覆盖：
- route_by_intent 根据用户输入推断应使用的工具
- route_by_intent 无匹配时返回 None
- route_by_intent 匹配未注册工具时返回 None
- get_tool_hint 返回推荐工具提示字符串
- get_tool_hint 无匹配时返回空字符串
"""

import pytest

from src.tools.base import ToolDefinition
from src.tools.registry import ToolRegistry
from src.tools.router import ToolRouter


async def _mock_handler(**kwargs):
    """模拟工具处理器 — 不做任何实际操作。"""
    return {"result": "mock"}


def _make_tool(name: str, description: str, category: str = "custom") -> ToolDefinition:
    """创建 mock ToolDefinition 的辅助函数。"""
    return ToolDefinition(
        name=name,
        description=description,
        parameters={"type": "object", "properties": {}},
        handler=_mock_handler,
        metadata={"category": category},
    )


class TestToolRouter:
    """测试 ToolRouter 的意图路由和工具推荐功能。"""

    @pytest.fixture
    def registry_with_calculator_and_search(self):
        """创建 ToolRegistry 并注册 calculator 和 web_search 工具。"""
        registry = ToolRegistry()
        registry.register(_make_tool("calculator", "执行数学计算", "compute"))
        registry.register(_make_tool("web_search", "搜索互联网信息", "search"))
        return registry

    @pytest.fixture
    def router_with_calculator_and_search(self, registry_with_calculator_and_search):
        """创建包含 calculator 和 web_search 的 ToolRouter。"""
        return ToolRouter(registry_with_calculator_and_search)

    def test_route_calculator_by_math_expression(self, router_with_calculator_and_search):
        """'计算 3+5' 应通过数字表达式模式匹配到 calculator。"""
        result = router_with_calculator_and_search.route_by_intent("计算 3+5")
        assert result == "calculator"

    def test_route_web_search_by_question(self, router_with_calculator_and_search):
        """'what is AI' 应通过 'what is' 模式匹配到 web_search。"""
        result = router_with_calculator_and_search.route_by_intent("what is AI")
        assert result == "web_search"

    def test_route_returns_none_for_greeting(self, router_with_calculator_and_search):
        """'hello' 不匹配任何工具模式，应返回 None。"""
        result = router_with_calculator_and_search.route_by_intent("hello")
        assert result is None

    def test_route_unregistered_weather_returns_none(self, router_with_calculator_and_search):
        """'今天天气怎么样' 匹配 weather 意图但工具未注册，应返回 None。"""
        result = router_with_calculator_and_search.route_by_intent("今天天气怎么样")
        assert result is None

    def test_route_calculator_by_calculate_keyword(self, router_with_calculator_and_search):
        """'计算圆周率' 应通过 'calculate' 关键词匹配到 calculator。"""
        result = router_with_calculator_and_search.route_by_intent("calculate the value of pi")
        assert result == "calculator"

    def test_route_web_search_by_find_keyword(self, router_with_calculator_and_search):
        """'find information about' 应通过 'find' 关键词匹配到 web_search。"""
        result = router_with_calculator_and_search.route_by_intent("find information about Python")
        assert result == "web_search"

    def test_route_fallback_to_web_search_for_question_words(self, router_with_calculator_and_search):
        """使用疑问词但不匹配任何已注册工具时应回退到 web_search。"""
        result = router_with_calculator_and_search.route_by_intent("who is the president")
        assert result == "web_search"

    def test_route_returns_none_for_empty_text(self, router_with_calculator_and_search):
        """空文本不匹配任何模式，应返回 None。"""
        result = router_with_calculator_and_search.route_by_intent("")
        assert result is None

    def test_get_tool_hint_returns_tool_name(self, router_with_calculator_and_search):
        """get_tool_hint 有匹配时应返回包含推荐工具名的字符串。"""
        hint = router_with_calculator_and_search.get_tool_hint("计算 3+5 的结果")
        assert "calculator" in hint
        assert "Consider using" in hint

    def test_get_tool_hint_returns_empty_for_no_match(self, router_with_calculator_and_search):
        """get_tool_hint 无匹配时应返回空字符串。"""
        hint = router_with_calculator_and_search.get_tool_hint("你好")
        assert hint == ""

    def test_get_tool_hint_returns_empty_for_unknown_text(self, router_with_calculator_and_search):
        """get_tool_hint 对无法匹配的文本返回空字符串。"""
        hint = router_with_calculator_and_search.get_tool_hint("blah blah blah")
        assert hint == ""

    def test_route_with_empty_registry(self):
        """空注册表下任何文本都应返回 None。"""
        registry = ToolRegistry()
        router = ToolRouter(registry)
        result = router.route_by_intent("search for something")
        assert result is None

    def test_get_tool_hint_with_empty_registry(self):
        """空注册表下 get_tool_hint 应返回空字符串。"""
        registry = ToolRegistry()
        router = ToolRouter(registry)
        hint = router.get_tool_hint("search for something")
        assert hint == ""

    def test_route_higher_score_wins(self, registry_with_calculator_and_search):
        """当多个工具都匹配时，应返回得分最高的工具。"""
        router = ToolRouter(registry_with_calculator_and_search)
        result = router.route_by_intent("calculate 3+5 and find the result")
        assert result == "calculator"