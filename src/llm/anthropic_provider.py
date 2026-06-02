"""Anthropic 提供者实现模块。

实现了 LLMProvider 抽象基类，通过 Anthropic API 与 Claude 系列模型交互。
由于 Anthropic API 的消息格式与 OpenAI 不同，需要额外的消息转换逻辑。
"""

import os  # 导入 os 模块，用于读取环境变量中的 API Key
from collections.abc import AsyncIterator  # 异步迭代器类型，用于流式返回
from typing import Any  # Any 类型，用于灵活的类型标注

from anthropic import AsyncAnthropic  # Anthropic 异步客户端

from src.llm.base import LLMProvider, LLMResponse, build_tool_definitions  # 导入抽象基类、响应类和工具转换函数
from src.llm.response_parser import parse_anthropic_response, parse_anthropic_stream_event  # Anthropic 响应解析函数
from src.llm.token_counter import count_message_tokens  # token 计数函数


class AnthropicProvider(LLMProvider):
    """Anthropic Claude 系列的 LLM 提供者实现。

    封装了 AsyncAnthropic 客户端，负责将内部统一消息格式转换为
    Anthropic 特有的消息格式，并处理系统消息、工具调用等差异。

    支持的模型包括：claude-opus-4-7、claude-sonnet-4-6、claude-haiku-4-5 等。
    """

    def __init__(
        self,
        model: str = "claude-sonnet-4-6",  # 默认使用 claude-sonnet-4-6 模型
        api_key: str | None = None,  # API 密钥，不提供则从环境变量 ANTHROPIC_API_KEY 读取
        base_url: str | None = None,  # 自定义 API 端点
    ):
        """初始化 Anthropic 提供者。

        Args:
            model: 模型名称，默认为 claude-sonnet-4-6
            api_key: API 密钥，None 时自动从环境变量获取
            base_url: 自定义 API 基础 URL
        """
        self.model = model  # 保存模型名称
        self.client = AsyncAnthropic(  # 创建异步 Anthropic 客户端实例
            api_key=api_key or os.getenv("ANTHROPIC_API_KEY"),  # 优先使用传入的 key，否则从环境变量读取
            base_url=base_url,  # 自定义 API 端点
        )

    async def chat(
        self,
        messages: list[dict[str, Any]],  # 对话消息列表（内部统一格式）
        tools: list[dict[str, Any]] | None = None,  # 可用的工具定义列表，可选
        *,  # 后续参数必须使用关键字方式传递
        temperature: float = 0.1,  # 采样温度
        max_tokens: int = 4096,  # 最大输出 token 数
    ) -> LLMResponse:
        """发送非流式聊天补全请求到 Anthropic API。

        在发送之前需要做两步转换：
        1. 提取系统消息（Anthropic 将其作为顶层参数而非普通消息）
        2. 将内部消息格式转换为 Anthropic 的 content block 格式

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
            "messages": self._convert_messages(messages),  # 将内部格式转换为 Anthropic 格式
            "temperature": temperature,  # 设置采样温度
            "max_tokens": max_tokens,  # 限制最大输出 token 数
        }

        # 提取系统消息：Anthropic 将 system 作为顶层参数，而非 messages 中的一个 role
        system = self._extract_system(messages)  # 从消息列表中提取并移除系统消息
        if system:  # 如果存在系统消息
            kwargs["system"] = system  # 将其作为顶层 system 参数传入

        if tools:  # 如果提供了工具定义
            kwargs["tools"] = build_tool_definitions(tools, "anthropic")  # 转换为 Anthropic 格式的工具定义

        response = await self.client.messages.create(**kwargs)  # 调用 Anthropic API 发送请求
        return parse_anthropic_response(response)  # 解析原始响应为统一的 LLMResponse 格式

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],  # 对话消息列表
        tools: list[dict[str, Any]] | None = None,  # 可用的工具定义列表，可选
        *,  # 后续参数必须使用关键字方式传递
        temperature: float = 0.1,  # 采样温度
        max_tokens: int = 4096,  # 最大输出 token 数
    ) -> AsyncIterator[LLMResponse]:
        """流式发送聊天补全请求到 Anthropic API。

        使用 Anthropic 的流式 API（messages.stream），通过异步上下文管理器
        迭代事件流中的每个事件，解析后产出归一化的响应片段。

        Args:
            messages: 对话历史消息列表
            tools: 可选的工具定义列表
            temperature: 采样温度
            max_tokens: 最大输出 token 数

        Yields:
            LLMResponse: 流式解析出的响应片段
        """
        kwargs: dict[str, Any] = {  # 构建 API 请求参数字典
            "model": self.model,  # 指定使用的模型
            "messages": self._convert_messages(messages),  # 转换消息格式
            "temperature": temperature,  # 设置采样温度
            "max_tokens": max_tokens,  # 限制最大输出 token 数
        }

        system = self._extract_system(messages)  # 提取并移除系统消息
        if system:  # 如果存在系统消息
            kwargs["system"] = system  # 作为顶层参数传入

        if tools:  # 如果提供了工具定义
            kwargs["tools"] = build_tool_definitions(tools, "anthropic")  # 转换为 Anthropic 格式

        accumulator: dict[str, Any] = {}  # 累加器，用于跨事件组装增量内容
        async with self.client.messages.stream(**kwargs) as stream:  # 使用异步上下文管理器打开流式连接
            async for event in stream:  # 异步迭代流式事件
                parsed = parse_anthropic_stream_event(event, accumulator)  # 解析当前事件
                if parsed is not None:  # 仅在消息停止事件时返回完整 LLMResponse
                    yield parsed  # 产出解析后的响应

    def count_tokens(self, messages: list[dict[str, Any]]) -> int:
        """估算给定消息列表的 token 数量。

        委托给 token_counter 模块，使用 Anthropic 的 token 计数策略。

        Args:
            messages: 需要计算 token 数的消息列表

        Returns:
            int: 估算的 token 总数
        """
        return count_message_tokens(messages, provider="anthropic")  # 使用 Anthropic 策略进行 token 估算

    def supports_tools(self) -> bool:
        """判断是否支持原生工具调用。

        Claude 系列模型均支持原生 tool use 功能。

        Returns:
            bool: 始终返回 True
        """
        return True  # Claude 系列模型均支持原生工具调用

    def max_context_tokens(self) -> int:
        """返回当前模型的最大上下文窗口 token 数。

        根据模型名称查找对应的上下文限制，Claude 系列默认 200000。

        Returns:
            int: 最大上下文 token 数
        """
        limits = {  # 各 Claude 模型的最大上下文 token 数映射表
            "claude-opus-4-7": 200000,  # Claude Opus 4 支持 200K 上下文
            "claude-sonnet-4-6": 200000,  # Claude Sonnet 4 支持 200K 上下文
            "claude-haiku-4-5-20251001": 200000,  # Claude Haiku 4.5 支持 200K 上下文
        }
        return limits.get(self.model, 200000)  # 查表获取限制，未知模型默认 200000

    def _extract_system(self, messages: list[dict[str, Any]]) -> str | None:
        """从消息列表中提取系统消息，并将其从列表中移除。

        Anthropic API 要求 system 消息作为顶层参数传递，而非放在 messages 数组中。
        此方法会直接修改传入的 messages 列表（原地移除 system 消息）。

        Args:
            messages: 消息列表（会被原地修改，移除所有 system 角色消息）

        Returns:
            str | None: 合并后的系统消息文本，如果没有系统消息则返回 None
        """
        system_parts = []  # 收集所有系统消息的内容
        non_system = []  # 收集非系统消息
        for m in messages:  # 遍历所有消息
            if m["role"] == "system":  # 如果是系统消息
                # 提取内容：如果是字符串直接使用，否则转为字符串
                system_parts.append(m["content"] if isinstance(m["content"], str) else str(m["content"]))
            else:  # 非系统消息
                non_system.append(m)  # 保留在非系统列表中

        # 原地修改 messages 列表：清空后仅保留非系统消息
        messages.clear()  # 清空原列表
        messages.extend(non_system)  # 重新填充非系统消息

        return "\n\n".join(system_parts) if system_parts else None  # 多条系统消息用双换行拼接，无系统消息返回 None

    def _convert_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """将内部统一消息格式转换为 Anthropic 期望的格式。

        主要转换点：
        1. assistant 消息中的 OpenAI 风格 tool_calls → Anthropic 的 content block 格式
        2. tool 角色的消息 → Anthropic 的 user 角色 + tool_result content block
        3. 其他消息原样转换

        Args:
            messages: 内部统一格式的消息列表

        Returns:
            list[dict[str, Any]]: Anthropic 格式的消息列表
        """
        converted = []  # 转换后的消息列表
        for m in messages:  # 遍历每条消息
            if m["role"] == "assistant" and "tool_calls" in m:  # 如果 assistant 消息中包含工具调用
                # OpenAI 风格的 tool_calls 需要转换为 Anthropic 的 content block 格式
                content: list[dict[str, Any]] = []  # Anthropic 的 content 是 block 列表而非纯文本
                if m.get("content"):  # 如果 assistant 还有文本内容
                    content.append({"type": "text", "text": m["content"]})  # 添加文本块
                for tc in m.get("tool_calls", []):  # 遍历所有工具调用
                    content.append({  # 每个工具调用作为一个 tool_use block
                        "type": "tool_use",  # Anthropic 的工具调用类型
                        "id": tc.get("id", ""),  # 工具调用 ID
                        "name": tc["function"]["name"] if "function" in tc else tc["name"],  # 兼容两种格式的工具名
                        "input": tc["function"]["arguments"]  # 工具调用参数
                        if "function" in tc  # OpenAI 格式：参数在 function.arguments 中
                        else tc.get("arguments", {}),  # 原生格式：参数直接在 arguments 中
                    })
                converted.append({"role": "assistant", "content": content})  # 添加转换后的 assistant 消息
            elif m["role"] == "tool":  # 工具执行结果消息
                converted.append({  # Anthropic 中工具结果作为 user 消息的 tool_result block
                    "role": "user",  # Anthropic 要求工具结果以 user 角色发送
                    "content": [
                        {
                            "type": "tool_result",  # 工具结果类型
                            "tool_use_id": m.get("tool_call_id", ""),  # 关联的工具调用 ID
                            "content": m.get("content", ""),  # 工具执行结果内容
                        }
                    ],
                })
            else:  # 普通消息（user、不含 tool_calls 的 assistant 等）
                converted.append({"role": m["role"], "content": m.get("content", "")})  # 直接按原格式转换
        return converted  # 返回 Anthropic 格式的消息列表