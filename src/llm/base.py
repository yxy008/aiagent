"""LLM 提供者抽象基协议模块。

所有 LLM 提供者（OpenAI、Anthropic、Azure、Ollama）都实现此协议。
该协议有意保持最小化 —— 仅包含 ReAct 循环所需的操作。
"""

from abc import ABC, abstractmethod  # 导入抽象基类和抽象方法装饰器
from collections.abc import AsyncIterator  # 导入异步迭代器类型，用于流式返回
from dataclasses import dataclass, field  # 导入数据类装饰器和字段工厂函数
from typing import Any  # 导入 Any 类型，用于灵活的类型标注


@dataclass  # 使用数据类自动生成 __init__、__repr__ 等方法
class ToolCall:
    """从 LLM 响应中解析出的工具调用数据类。

    表示 LLM 请求调用某个工具（函数）的完整信息，
    包含工具调用的唯一标识、工具名称和调用参数。
    """

    id: str  # 工具调用的唯一标识符，用于关联请求与响应
    name: str  # 被调用的工具/函数名称
    arguments: dict[str, Any]  # 传递给工具的参数字典，键为参数名，值为参数值


@dataclass  # 使用数据类自动生成常用方法
class LLMResponse:
    """跨所有提供者统一格式的 LLM 响应数据类。

    将不同 LLM 提供者（OpenAI、Anthropic 等）的原始响应
    归一化为统一的内部表示，方便上层代码统一处理。
    """

    content: str | None = None  # LLM 返回的文本内容，纯文本回答时使用；无文本时可为 None
    tool_calls: list[ToolCall] = field(default_factory=list)  # 工具调用列表，默认空列表
    finish_reason: str = "stop"  # 响应结束原因，默认为 "stop"（正常结束）
    usage: dict[str, int] = field(default_factory=dict)  # token 用量统计，包含 input_tokens 和 output_tokens
    model: str = ""  # 实际使用的模型名称

    @property  # 将 has_tool_calls 定义为只读属性，调用时无需加括号
    def has_tool_calls(self) -> bool:
        """判断响应中是否包含工具调用请求。

        Returns:
            bool: 如果 tool_calls 列表非空则返回 True，否则返回 False
        """
        return len(self.tool_calls) > 0  # 工具调用列表长度大于 0 表示存在工具调用

    @property  # 将 is_final_answer 定义为只读属性
    def is_final_answer(self) -> bool:
        """判断响应是否为最终文本回答（而非工具调用请求）。

        最终回答的特征：没有工具调用请求，且存在文本内容。

        Returns:
            bool: 如果是最终文本回答则返回 True
        """
        return not self.has_tool_calls and self.content is not None  # 无工具调用且有文本内容时才是最终回答


class LLMProvider(ABC):
    """LLM 提供者抽象基类，定义了所有 LLM 提供者必须实现的协议。

    每个提供者子类负责将内部统一格式的消息和工具定义
    转换为特定提供者 API 所需的格式，并将 API 响应转换回统一格式。

    子类必须实现以下抽象方法：chat、chat_stream、count_tokens、
    supports_tools、max_context_tokens。
    """

    @abstractmethod  # 标记为抽象方法，子类必须实现
    async def chat(
        self,
        messages: list[dict[str, Any]],  # 消息列表，每条消息包含 role 和 content
        tools: list[dict[str, Any]] | None = None,  # 可用的工具定义列表，可选
        *,  # 星号表示后续参数必须使用关键字方式传递
        temperature: float = 0.1,  # 生成温度，控制输出随机性，越低越确定
        max_tokens: int = 4096,  # 最大生成 token 数
    ) -> LLMResponse:
        """发送一次性的聊天补全请求，返回归一化后的响应。

        非流式调用，会等待完整响应生成后再返回。

        Args:
            messages: 对话历史消息列表
            tools: 可选的工具定义列表
            temperature: 采样温度
            max_tokens: 最大输出 token 数

        Returns:
            LLMResponse: 归一化后的 LLM 响应
        """
        ...  # 抽象方法占位，实际实现在子类中

    @abstractmethod  # 标记为抽象方法，子类必须实现
    async def chat_stream(
        self,
        messages: list[dict[str, Any]],  # 消息列表
        tools: list[dict[str, Any]] | None = None,  # 可用的工具定义列表，可选
        *,  # 后续参数必须使用关键字方式传递
        temperature: float = 0.1,  # 生成温度
        max_tokens: int = 4096,  # 最大生成 token 数
    ) -> AsyncIterator[LLMResponse]:
        """流式发送聊天补全请求，随着 token 生成逐步返回部分响应。

        适用于需要实时展示生成内容的场景，通过异步迭代器逐个产出响应片段。

        Args:
            messages: 对话历史消息列表
            tools: 可选的工具定义列表
            temperature: 采样温度
            max_tokens: 最大输出 token 数

        Yields:
            LLMResponse: 流式返回的归一化响应片段
        """
        ...  # 抽象方法占位

    @abstractmethod  # 标记为抽象方法
    def count_tokens(self, messages: list[dict[str, Any]]) -> int:
        """估算给定消息列表的 token 数量。

        用于上下文窗口管理，判断是否接近或超出模型的最大上下文限制。

        Args:
            messages: 需要计算 token 数的消息列表

        Returns:
            int: 估算的 token 总数
        """
        ...

    @abstractmethod  # 标记为抽象方法
    def supports_tools(self) -> bool:
        """判断该提供者是否支持原生的工具/函数调用功能。

        某些提供者（如较旧的模型或本地模型）可能不支持原生工具调用，
        此时上层代码需要采用其他策略（如通过提示词模拟工具调用）。

        Returns:
            bool: 支持原生工具调用返回 True，否则返回 False
        """
        ...

    @abstractmethod  # 标记为抽象方法
    def max_context_tokens(self) -> int:
        """返回该模型最大上下文窗口的 token 数量。

        用于判断当前对话历史是否超出模型处理能力，
        以便在必要时进行上下文压缩或截断。

        Returns:
            int: 最大上下文 token 数
        """
        ...


def build_tool_definitions(tools: list[dict[str, Any]], provider_type: str) -> list[dict[str, Any]]:
    """将内部统一格式的工具定义转换为特定提供者的格式。

    不同 LLM 提供者对工具/函数的定义格式不同：
    - OpenAI 使用 {"type": "function", "function": {...}} 格式
    - Anthropic 使用 {"name": ..., "description": ..., "input_schema": ...} 格式

    Args:
        tools: 内部统一格式的工具定义列表，每条格式为：
               {"name": str, "description": str, "parameters": JSONSchema}
        provider_type: 提供者类型标识，"openai" 或 "anthropic"

    Returns:
        提供者特定格式的工具定义列表，可直接传递给对应 API

    Raises:
        ValueError: 当 provider_type 不是已知的提供者类型时抛出
    """
    if provider_type == "openai":  # OpenAI 格式转换
        return [
            {
                "type": "function",  # OpenAI 要求顶层 type 为 "function"
                "function": {
                    "name": t["name"],  # 工具名称
                    "description": t["description"],  # 工具描述，帮助模型理解何时调用
                    "parameters": t["parameters"],  # JSON Schema 格式的参数定义
                },
            }
            for t in tools  # 遍历所有工具定义进行转换
        ]
    elif provider_type == "anthropic":  # Anthropic 格式转换
        return [
            {
                "name": t["name"],  # 工具名称
                "description": t["description"],  # 工具描述
                "input_schema": t["parameters"],  # Anthropic 使用 input_schema 而非 parameters
            }
            for t in tools  # 遍历所有工具定义进行转换
        ]
    else:  # 未知的提供者类型
        raise ValueError(f"Unknown provider type: {provider_type}")  # 抛出异常提示不支持的提供者类型