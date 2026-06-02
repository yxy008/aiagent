"""工具定义基类模块 - 定义所有工具必须遵循的统一契约（contract）。

本模块提供了 ToolDefinition 数据类，它是整个工具系统的核心抽象。
每个工具（搜索、计算器、天气等）都会被封装为一个 ToolDefinition 实例，
这样工具执行器、注册表和路由器都可以用统一的方式操作任何工具。
"""

from dataclasses import dataclass, field  # dataclass 自动生成 __init__/__repr__，field 提供默认工厂函数
from typing import Any, Callable  # Any 用于灵活的类型，Callable 用于处理器函数签名


@dataclass
class ToolDefinition:
    """工具的完整定义，Agent 可以使用的每个工具都通过此类描述。

    属性说明：
        name:        工具的唯一标识符（例如 "web_search"）
        description: 自然语言描述，供 LLM 判断何时应该使用该工具
        parameters:  JSON Schema 格式的工具输入参数定义
        handler:     异步可调用对象，负责执行工具的核心逻辑
        metadata:    执行配置元数据（超时、重试次数、是否需要沙箱等）
    """

    name: str  # 工具名称，在 ToolRegistry 中必须唯一
    description: str  # 给 LLM 看的工具用途说明
    parameters: dict[str, Any]  # JSON Schema 参数定义，描述工具接受哪些输入
    handler: Callable[..., Any]  # 异步处理器函数，执行实际工具逻辑

    # 工具元数据字典，提供运行时配置信息
    # 使用 field 的 default_factory 确保每个实例都获得自己的字典副本（mutable default 的安全初始化）
    metadata: dict[str, Any] = field(default_factory=lambda: {
        "category": "custom",               # 工具分类：custom/serach/compute/data/browser
        "display_name": "",                  # 中文展示名，空字符串时 fallback 到 name
        "description_zh": "",                # 中文描述，空字符串时 fallback 到 description
        "category_zh": "",                   # 中文分类，空字符串时 fallback 到 category
        "cost_estimate_usd": 0.0,           # 预估每次调用的费用（美元）
        "timeout_ms": 15000,                # 超时时间（毫秒），默认 15 秒
        "max_retries": 2,                   # 最大重试次数，0 表示不重试
        "requires_auth": False,             # 是否需要 API 认证密钥
        "parallelizable": True,             # 是否可与其他工具并行执行
        "sandbox_required": False,          # 是否需要沙箱环境隔离执行
        "risk_level": "low",                # 风险等级：low/medium/high
    })

    async def execute(self, **kwargs: Any) -> Any:
        """使用给定的关键字参数执行工具处理器。

        这是一个便捷方法，使得调用方可以像 tool.execute(query="hello") 这样调用。
        实际上是委托给 self.handler 这个异步函数。
        """
        return await self.handler(**kwargs)  # 将全部关键字参数传递给处理器

    def to_openai_function(self) -> dict[str, Any]:
        """将工具定义转换为 OpenAI 的 function-calling 格式。

        OpenAI API 要求工具以 {"type": "function", "function": {...}} 格式传递。
        返回结构：
            {
                "type": "function",
                "function": {
                    "name": "工具名称",
                    "description": "工具描述",
                    "parameters": JSON_Schema参数定义
                }
            }
        """
        return {
            "type": "function",              # OpenAI 要求的固定类型字段
            "function": {
                "name": self.name,           # 函数名称，LLM 通过此字段决定调用哪个工具
                "description": self.description,  # 函数描述，帮助 LLM 判断适用场景
                "parameters": self.parameters,    # JSON Schema 格式的参数定义
            },
        }

    def to_anthropic_tool(self) -> dict[str, Any]:
        """将工具定义转换为 Anthropic 的 tool-use 格式。

        Anthropic API 要求的格式与 OpenAI 不同，字段名和结构有差异。
        返回结构：
            {
                "name": "工具名称",
                "description": "工具描述",
                "input_schema": JSON_Schema参数定义
            }
        """
        return {
            "name": self.name,               # 工具名称
            "description": self.description,  # 工具描述
            "input_schema": self.parameters,  # Anthropic 使用 input_schema 而非 parameters
        }

    def to_dict(self) -> dict[str, Any]:
        """转换为内部字典格式，用于提示词构建和上下文组装。

        与 OpenAI/Anthropic 格式不同，这是一个更简洁的内部表示，
        用于在构建系统提示词时向 LLM 展示可用的工具列表。
        """
        return {
            "name": self.name,           # 工具名称
            "description": self.description,  # 工具描述
            "parameters": self.parameters,    # JSON Schema 参数
        }