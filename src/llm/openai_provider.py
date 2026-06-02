"""OpenAI 提供者实现模块。

实现了 LLMProvider 抽象基类，通过 OpenAI 兼容 API 与 LLM 交互。
此提供者同时支持 OpenAI 官方 API、Azure OpenAI、Ollama 等
兼容 OpenAI API 格式的服务。
"""

import os  # 导入 os 模块，用于读取环境变量中的 API Key
from collections.abc import AsyncIterator  # 异步迭代器类型，用于流式返回
from typing import Any  # Any 类型，用于灵活的类型标注

from openai import AsyncOpenAI  # OpenAI 异步客户端

from src.llm.base import LLMProvider, LLMResponse  # 导入抽象基类和归一化响应类
from src.llm.response_parser import parse_openai_response, parse_openai_stream_chunk  # 导入 OpenAI 响应解析函数
from src.llm.token_counter import count_message_tokens  # 导入 token 计数函数


class OpenAIProvider(LLMProvider):
    """OpenAI 兼容的 LLM 提供者实现。

    封装了 AsyncOpenAI 客户端，支持非流式和流式两种对话模式，
    并自动根据模型名称返回对应的最大上下文 token 数。

    支持的模型包括：gpt-4o、gpt-4o-mini、gpt-4-turbo、gpt-4、gpt-3.5-turbo 等。
    """

    def __init__(
        self,
        model: str = "gpt-4o",  # 默认使用 gpt-4o 模型
        api_key: str | None = None,  # API 密钥，不提供则从环境变量 OPENAI_API_KEY 读取
        base_url: str | None = None,  # 自定义 API 端点，用于代理或兼容服务
    ):
        """初始化 OpenAI 提供者。

        Args:
            model: 模型名称，默认为 gpt-4o
            api_key: API 密钥，None 时自动从环境变量获取
            base_url: 自定义 API 基础 URL，用于 Azure/Ollama 等兼容服务
        """
        self.model = model  # 保存模型名称，后续请求中使用
        self.client = AsyncOpenAI(  # 创建异步 OpenAI 客户端实例
            api_key=api_key or os.getenv("OPENAI_API_KEY"),  # 优先使用传入的 key，否则从环境变量读取
            base_url=base_url,  # 自定义 API 端点，为 None 时使用 OpenAI 默认地址
        )

    async def chat(
        self,
        messages: list[dict[str, Any]],  # 对话消息列表
        tools: list[dict[str, Any]] | None = None,  # 可用的工具定义列表，可选
        *,  # 后续参数必须使用关键字方式传递
        temperature: float = 0.1,  # 采样温度，0.1 表示输出较为确定性
        max_tokens: int = 4096,  # 最大输出 token 数
    ) -> LLMResponse:
        """发送非流式聊天补全请求。

        构建请求参数后调用 OpenAI API，等待完整响应后解析为 LLMResponse。

        Args:
            messages: 对话历史消息列表
            tools: 可选的工具定义列表
            temperature: 采样温度
            max_tokens: 最大输出 token 数

        Returns:
            LLMResponse: 归一化后的响应对象
        """
        kwargs: dict[str, Any] = {  # 构建 API 请求参数字典
            "model": self.model,  # 指定使用的模型
            "messages": messages,  # 传入对话消息
            "temperature": temperature,  # 设置采样温度
            "max_tokens": max_tokens,  # 限制最大输出 token 数
        }
        if tools:  # 如果提供了工具定义
            kwargs["tools"] = tools  # 将工具定义加入请求参数
            kwargs["tool_choice"] = "auto"  # 让模型自动决定是否调用工具

        response = await self.client.chat.completions.create(**kwargs)  # 调用 OpenAI API 发送请求
        return parse_openai_response(response)  # 解析原始响应为统一的 LLMResponse 格式

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],  # 对话消息列表
        tools: list[dict[str, Any]] | None = None,  # 可用的工具定义列表，可选
        *,  # 后续参数必须使用关键字方式传递
        temperature: float = 0.1,  # 采样温度
        max_tokens: int = 4096,  # 最大输出 token 数
    ) -> AsyncIterator[LLMResponse]:
        """流式发送聊天补全请求，逐步产出响应片段。

        通过异步迭代器逐个产出解析后的响应块，适用于实时展示场景。
        使用累加器（accumulator）跨多个 chunk 组装完整的工具调用信息。

        Args:
            messages: 对话历史消息列表
            tools: 可选的工具定义列表
            temperature: 采样温度
            max_tokens: 最大输出 token 数

        Yields:
            LLMResponse: 流式解析出的响应片段（仅在每个 chunk 有完整内容时产出）
        """
        kwargs: dict[str, Any] = {  # 构建 API 请求参数字典
            "model": self.model,  # 指定使用的模型
            "messages": messages,  # 传入对话消息
            "temperature": temperature,  # 设置采样温度
            "max_tokens": max_tokens,  # 限制最大输出 token 数
            "stream": True,  # 启用流式模式
            "stream_options": {"include_usage": True},  # 请求在流式响应中包含 token 用量信息
        }
        if tools:  # 如果提供了工具定义
            kwargs["tools"] = tools  # 将工具定义加入请求参数
            kwargs["tool_choice"] = "auto"  # 让模型自动决定是否调用工具

        stream = await self.client.chat.completions.create(**kwargs)  # 发起流式 API 请求
        accumulator: dict[str, Any] = {}  # 累加器，用于跨 chunk 组装增量内容（如工具调用参数分段到达）
        async for chunk in stream:  # 异步迭代流式响应的每个 chunk
            parsed = parse_openai_stream_chunk(chunk, accumulator)  # 解析当前 chunk，累加器会逐步构建完整内容
            if parsed is not None:  # 仅在 chunk 包含完整信息时才产出（流结束时返回完整 LLMResponse）
                yield parsed  # 产出解析后的响应

    def count_tokens(self, messages: list[dict[str, Any]]) -> int:
        """估算给定消息列表的 token 数量。

        委托给 token_counter 模块的 count_message_tokens 函数，
        使用 OpenAI 的 token 计数策略。

        Args:
            messages: 需要计算 token 数的消息列表

        Returns:
            int: 估算的 token 总数
        """
        return count_message_tokens(messages, provider="openai")  # 使用 OpenAI 策略进行 token 估算

    def supports_tools(self) -> bool:
        """判断是否支持原生工具调用。

        OpenAI 模型（gpt-4 系列、gpt-3.5-turbo 等）均支持原生 function calling。

        Returns:
            bool: 始终返回 True
        """
        return True  # OpenAI 系列模型均支持原生工具调用

    def max_context_tokens(self) -> int:
        """返回当前模型的最大上下文窗口 token 数。

        根据模型名称查找对应的上下文限制，未匹配的模型默认使用 128000。

        Returns:
            int: 最大上下文 token 数
        """
        limits = {  # 各模型的最大上下文 token 数映射表
            "gpt-4o": 128000,  # GPT-4o 支持 128K 上下文
            "gpt-4o-mini": 128000,  # GPT-4o-mini 支持 128K 上下文
            "gpt-4-turbo": 128000,  # GPT-4 Turbo 支持 128K 上下文
            "gpt-4": 8192,  # 原始 GPT-4 仅支持 8K 上下文
            "gpt-3.5-turbo": 16385,  # GPT-3.5 Turbo 支持约 16K 上下文
        }
        return limits.get(self.model, 128000)  # 查表获取限制，未知模型默认 128000