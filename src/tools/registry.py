"""工具注册表模块 - 所有可用工具的中心化内存注册表。

ToolRegistry 是工具系统的核心枢纽，所有工具在启动时通过 register() 注册到此，
后续执行、路由、格式转换等操作都通过注册表来查找和管理工具。
"""

from difflib import get_close_matches  # 用于模糊匹配工具名，实现容错查找
from typing import Any

from src.tools.base import ToolDefinition  # 所有工具注册为 ToolDefinition 实例


class ToolRegistry:
    """所有 Agent 可用工具的线程安全注册表。

    工具在启动时调用 register() 进行注册。注册表可以将工具转换为
    不同 LLM 提供商（OpenAI、Anthropic）所需的 function-calling 格式。

    使用方式：
        registry = ToolRegistry()
        registry.register(web_search_tool)
        tool = registry.get("web_search")
    """

    def __init__(self):
        """初始化空的工具注册表。"""
        self._tools: dict[str, ToolDefinition] = {}  # 以工具名为 key 的内部字典

    def register(self, tool: ToolDefinition) -> None:
        """注册一个工具到注册表中。

        如果工具名已存在（重复注册），抛出 ValueError 异常。
        这样做是为了防止意外覆盖已注册的工具。

        参数：
            tool: 要注册的 ToolDefinition 实例

        异常：
            ValueError: 当同名工具已被注册时
        """
        if tool.name in self._tools:
            # 防止重复注册导致已有工具被覆盖
            raise ValueError(f"Tool '{tool.name}' is already registered.")
        self._tools[tool.name] = tool  # 以工具名为键存储

    def unregister(self, name: str) -> bool:
        """从注册表中移除指定工具。

        用于运行时动态禁用工具，移除后 LLM 将无法调用该工具。

        参数：
            name: 要移除的工具名称

        返回：
            True 表示成功移除，False 表示工具不存在
        """
        if name in self._tools:
            del self._tools[name]
            return True
        return False

    def get(self, name: str) -> ToolDefinition | None:
        """根据精确名称查找工具。

        参数：
            name: 工具名称（精确匹配）

        返回：
            找到的 ToolDefinition 实例，如果未找到则返回 None
        """
        return self._tools.get(name)  # 字典查找，O(1) 时间复杂度

    def fuzzy_find(self, name: str, cutoff: float = 0.6) -> ToolDefinition | None:
        """对工具名称进行模糊匹配，用于错误恢复场景。

        当 LLM 返回的工具名有轻微拼写错误或大小写差异时，
        通过 difflib 的字符串相似度算法找到最接近的匹配。

        参数：
            name: 要查找的工具名（可能有误差）
            cutoff: 相似度阈值（0.0-1.0），低于此值不会匹配，默认 0.6

        返回：
            最匹配的 ToolDefinition 实例，如果相似度不足或没有接近匹配则返回 None
        """
        matches = get_close_matches(name, self._tools.keys(), n=1, cutoff=cutoff)
        if matches:
            return self._tools[matches[0]]  # 返回相似度最高的匹配
        return None

    def list_names(self) -> list[str]:
        """返回所有已注册工具的名称列表。

        用于向 LLM 展示可用的工具名称，或者用于调试和日志输出。
        """
        return list(self._tools.keys())  # 将 dict_keys 转换为 list

    def get_all(self) -> list[ToolDefinition]:
        """返回所有已注册工具的完整定义列表。

        用于批量操作，例如获取全部工具的 schema 或构建系统提示词。
        """
        return list(self._tools.values())  # 将 dict_values 转换为 list

    def get_by_category(self, category: str) -> list[ToolDefinition]:
        """根据分类（category）筛选工具。

        工具在 metadata 中设置 "category" 字段（如 "search", "compute", "data", "browser"），
        此方法可以筛选出特定分类下的所有工具。

        参数：
            category: 工具分类名称

        返回：
            属于该分类的工具定义列表
        """
        return [t for t in self._tools.values() if t.metadata.get("category") == category]

    def to_openai_format(self) -> list[dict[str, Any]]:
        """将所有工具转换为 OpenAI function-calling 格式的列表。

        可以直接作为 OpenAI API 调用中的 tools 参数传入。
        返回格式：
            [{"type": "function", "function": {"name": ..., "description": ..., "parameters": ...}}, ...]
        """
        return [t.to_openai_function() for t in self._tools.values()]

    def to_anthropic_format(self) -> list[dict[str, Any]]:
        """将所有工具转换为 Anthropic tool-use 格式的列表。

        可以直接作为 Anthropic API 调用中的 tools 参数传入。
        返回格式：
            [{"name": ..., "description": ..., "input_schema": ...}, ...]
        """
        return [t.to_anthropic_tool() for t in self._tools.values()]

    def to_dict_list(self) -> list[dict[str, Any]]:
        """将所有工具转换为内部字典格式的列表。

        用于提示词构建和上下文组装，比 API 格式更简洁。
        """
        return [t.to_dict() for t in self._tools.values()]

    @property
    def tool_count(self) -> int:
        """已注册工具的总数量（只读属性）。

        用于监控、日志和条件判断。
        """
        return len(self._tools)