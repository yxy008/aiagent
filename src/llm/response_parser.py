"""LLM 响应解析器模块 —— 将各提供者的原始响应解析为统一的内部格式。

本模块是提供者适配层的关键部分，负责将 OpenAI 和 Anthropic 的
原始 API 响应（包括流式和非流式）转换为 LLMResponse 统一格式。

提供 4 个公开解析函数和 1 个内部容错 JSON 解析函数：
- parse_openai_response: 解析 OpenAI 非流式响应
- parse_openai_stream_chunk: 解析 OpenAI 流式 chunk
- parse_anthropic_response: 解析 Anthropic 非流式响应
- parse_anthropic_stream_event: 解析 Anthropic 流式事件
- _tolerant_json_parse: 容错 JSON 解析（处理 LLM 生成的不规范 JSON）
"""

import json  # 导入 json 模块，用于解析工具调用参数
import re  # 导入正则模块，用于容错解析中的模式匹配
from typing import Any  # Any 类型，用于灵活的类型标注

from src.llm.base import LLMResponse, ToolCall  # 导入归一化响应类和工具调用数据类


def parse_openai_response(response: Any) -> LLMResponse:
    """解析 OpenAI 非流式聊天补全响应，转换为 LLMResponse。

    从 OpenAI API 的 chat.completions.create 返回的原始响应中提取：
    - 文本内容（message.content）
    - 工具调用（message.tool_calls）
    - 结束原因（choice.finish_reason）
    - token 用量（response.usage）
    - 模型名称（response.model）

    Args:
        response: OpenAI API 返回的原始 ChatCompletion 响应对象

    Returns:
        LLMResponse: 归一化后的响应对象
    """
    if not response or not getattr(response, "choices", None):
        # 记录原始响应内容，便于排查 API 代理问题
        import structlog
        logger = structlog.get_logger()
        raw_info = ""
        try:
            raw_info = str(response)[:500] if response else "None"
        except Exception:
            raw_info = "<无法序列化>"
        logger.error("llm.empty_choices", raw_response=raw_info)
        return LLMResponse(
            content=None,
            tool_calls=[],
            finish_reason="error",
            usage={},
            model="",
        )

    choice = response.choices[0]
    message = choice.message if choice else None

    tool_calls = []
    if message and message.tool_calls:
        for tc in message.tool_calls:
            try:
                args = json.loads(tc.function.arguments)
            except json.JSONDecodeError:
                args = _tolerant_json_parse(tc.function.arguments)
            tool_calls.append(
                ToolCall(id=tc.id, name=tc.function.name, arguments=args)
            )

    return LLMResponse(
        content=message.content if message else None,
        tool_calls=tool_calls,
        finish_reason=choice.finish_reason if choice else "stop",
        usage={
            "input_tokens": response.usage.prompt_tokens if response.usage else 0,
            "output_tokens": response.usage.completion_tokens if response.usage else 0,
        },
        model=response.model if hasattr(response, "model") else "",
    )


def parse_openai_stream_chunk(chunk: Any, accumulator: dict[str, Any]) -> LLMResponse | None:
    """解析 OpenAI 流式响应的单个 chunk。

    流式响应中，工具调用的信息是分段到达的（如 id、name、arguments 分开发送），
    所以需要一个累加器（accumulator）来跨 chunk 组装完整信息。

    当 finish_reason 出现时（即流结束时），返回完整的 LLMResponse；
    否则返回 None，表示当前 chunk 不足以构成完整响应。

    Args:
        chunk: OpenAI 流式响应的单个 ChatCompletionChunk 对象
        accumulator: 跨 chunk 的累加器字典，会在此函数中被修改（原地更新）

    Returns:
        LLMResponse | None: 流结束时返回完整响应，否则返回 None
    """
    delta = chunk.choices[0].delta if chunk.choices else None
    if delta is None:
        return None

    # 初始化累加器中的字段（首次遇到时设置为默认值）
    if accumulator.get("content") is None:  # 如果累加器中没有 content 字段
        accumulator["content"] = ""  # 初始化为空字符串
    if accumulator.get("tool_calls") is None:  # 如果累加器中没有 tool_calls 字段
        accumulator["tool_calls"] = {}  # 初始化为空字典（key 为工具调用索引）

    if delta.content:  # 如果当前 delta 包含文本增量
        accumulator["content"] += delta.content  # 将文本增量追加到累加器的 content 中

    if delta.tool_calls:  # 如果当前 delta 包含工具调用增量
        for tc in delta.tool_calls:  # 遍历每个工具调用增量
            idx = tc.index  # 获取工具调用的索引（区分同一响应中的多个工具调用）
            if idx not in accumulator["tool_calls"]:  # 如果是新的工具调用（首次出现此索引）
                accumulator["tool_calls"][idx] = {  # 为这个索引创建新的累加条目
                    "id": tc.id or "",  # 工具调用 ID（可能为空字符串，后续 chunk 补全）
                    "name": "",  # 工具名称（流式传输中分段到达）
                    "arguments": "",  # 工具参数 JSON 字符串（流式传输中分段到达）
                }
            if tc.id:  # 如果当前 chunk 提供了工具调用 ID
                accumulator["tool_calls"][idx]["id"] = tc.id  # 更新累加器中的 ID
            if tc.function and tc.function.name:  # 如果提供了函数名称
                accumulator["tool_calls"][idx]["name"] += tc.function.name  # 追加函数名（可能是分段传输）
            if tc.function and tc.function.arguments:  # 如果提供了函数参数
                accumulator["tool_calls"][idx]["arguments"] += tc.function.arguments  # 追加参数 JSON 片段

    finish = chunk.choices[0].finish_reason  # 获取当前 chunk 的结束原因
    if finish:  # 如果存在结束原因，说明流式传输已结束
        tool_calls = []  # 初始化最终的工具调用列表
        for tc_data in accumulator.get("tool_calls", {}).values():  # 遍历累加器中所有工具调用
            if tc_data["name"]:  # 只有名称非空的工具调用才有效
                try:
                    args = json.loads(tc_data["arguments"])  # 尝试将拼接好的 JSON 参数字符串解析为字典
                except json.JSONDecodeError:  # 解析失败时
                    args = _tolerant_json_parse(tc_data["arguments"])  # 使用容错解析器
                tool_calls.append(  # 构造 ToolCall 对象并加入列表
                    ToolCall(id=tc_data["id"], name=tc_data["name"], arguments=args)
                )

        return LLMResponse(  # 构建最终的归一化响应对象
            content=accumulator.get("content") or None,  # 空字符串转为 None
            tool_calls=tool_calls,  # 解析后的工具调用列表
            finish_reason=finish,  # 流式结束原因
        )
    return None  # 流尚未结束，不返回任何内容


def parse_anthropic_response(response: Any) -> LLMResponse:
    """解析 Anthropic 非流式消息响应，转换为 LLMResponse。

    Anthropic 的响应结构不同于 OpenAI：
    - 内容以 content block 列表形式返回（每个 block 有 type 字段）
    - text block 包含纯文本
    - tool_use block 包含工具调用信息
    - stop_reason 表示结束原因

    Args:
        response: Anthropic API 返回的原始 Message 响应对象

    Returns:
        LLMResponse: 归一化后的响应对象
    """
    content = ""  # 累积的文本内容
    tool_calls = []  # 工具调用列表

    for block in response.content:  # 遍历 Anthropic 响应的每个 content block
        if block.type == "text":  # 如果是文本块
            content += block.text  # 将文本追加到累积内容中
        elif block.type == "tool_use":  # 如果是工具调用块
            tool_calls.append(  # 直接构造 ToolCall（Anthropic 的参数已是字典格式）
                ToolCall(id=block.id, name=block.name, arguments=block.input)  # input 字段直接就是参数字典
            )

    return LLMResponse(  # 构建并返回归一化响应对象
        content=content or None,  # 空字符串转为 None
        tool_calls=tool_calls,  # 解析后的工具调用列表
        finish_reason=response.stop_reason or "stop",  # Anthropic 用 stop_reason 而非 finish_reason
        usage={
            "input_tokens": response.usage.input_tokens if response.usage else 0,  # 输入 token 数
            "output_tokens": response.usage.output_tokens if response.usage else 0,  # 输出 token 数
        },
        model=response.model,  # 实际使用的模型名称
    )


def parse_anthropic_stream_event(event: Any, accumulator: dict[str, Any]) -> LLMResponse | None:
    """解析 Anthropic 流式事件的单个事件。

    Anthropic 流式 API 返回多种事件类型，各事件代表流的不同阶段：
    - content_block_start: 新的内容块开始（文本或工具调用）
    - content_block_delta: 内容块的增量更新（文本增量或 JSON 增量）
    - message_delta: 消息级别的更新（如 token 用量信息）
    - message_stop: 消息流结束，此时整合所有累积的数据返回 LLMResponse

    累加器用于跨事件追踪文本块和工具调用的累积状态。

    Args:
        event: Anthropic 流式事件对象
        accumulator: 跨事件的累加器字典，会在此函数中被修改

    Returns:
        LLMResponse | None: message_stop 事件时返回完整响应，否则返回 None
    """
    if event.type == "content_block_start":  # 新内容块开始事件
        idx = event.index  # 获取该内容块的索引（同一响应中可能有多个 block）
        if event.content_block.type == "tool_use":  # 如果新块是工具调用
            accumulator.setdefault("tool_calls", {})[idx] = {  # 在累加器中为此索引创建工具调用条目
                "id": event.content_block.id,  # 工具调用 ID（在此事件中已完整）
                "name": event.content_block.name,  # 工具名称（在此事件中已完整）
                "input": {},  # 工具参数初始化为空字典（JSON 增量会逐步填充）
            }
        elif event.content_block.type == "text":  # 如果新块是文本
            accumulator.setdefault("text_blocks", {})[idx] = ""  # 在累加器中为此索引创建空文本条目

    elif event.type == "content_block_delta":  # 内容块增量更新事件
        idx = event.index  # 获取内容块索引
        if event.delta.type == "text_delta":  # 如果是文本增量
            accumulator.setdefault("text_blocks", {})  # 确保 text_blocks 字典存在
            accumulator["text_blocks"][idx] = (  # 将增量文本追加到对应索引的文本条目中
                accumulator["text_blocks"].get(idx, "") + event.delta.text  # 获取已有文本 + 新文本
            )
        elif event.delta.type == "input_json_delta":  # 如果是工具参数 JSON 增量
            tc = accumulator.get("tool_calls", {}).get(idx, {})  # 获取对应索引的工具调用条目
            # 将分段 JSON 累积在 _partial_json 中，因为直接 JSON.parse 分段数据会失败
            tc["_partial_json"] = tc.get("_partial_json", "") + event.delta.partial_json  # 累积 JSON 片段

    elif event.type == "message_delta":  # 消息级别增量事件（包含 token 用量统计）
        if event.usage:  # 如果包含用量信息
            accumulator["usage"] = {  # 将用量信息存入累加器
                "input_tokens": event.usage.input_tokens,  # 输入 token 数
                "output_tokens": event.usage.output_tokens,  # 输出 token 数
            }

    elif event.type == "message_stop":  # 消息流结束事件——此时整合所有累积数据
        content_parts = []  # 收集所有文本块的内容
        for _, text in sorted(accumulator.get("text_blocks", {}).items()):  # 按索引排序遍历文本块
            content_parts.append(text)  # 收集文本内容

        tool_calls = []  # 初始化工具调用列表
        for tc_data in accumulator.get("tool_calls", {}).values():  # 遍历所有工具调用
            if "_partial_json" in tc_data:  # 如果存在累积的分段 JSON
                try:
                    tc_data["input"] = json.loads(tc_data.pop("_partial_json"))  # 尝试解析累积的完整 JSON
                except json.JSONDecodeError:  # JSON 解析失败时
                    tc_data["input"] = _tolerant_json_parse(tc_data.pop("_partial_json"))  # 使用容错解析
            tool_calls.append(  # 构造 ToolCall 对象
                ToolCall(id=tc_data["id"], name=tc_data["name"], arguments=tc_data.get("input", {}))  # 使用解析后的参数
            )

        return LLMResponse(  # 构建最终的归一化响应对象
            content="".join(content_parts) or None,  # 合并所有文本块，空字符串转为 None
            tool_calls=tool_calls,  # 解析后的工具调用列表
            finish_reason="stop",  # 流正常结束，默认为 "stop"
            usage=accumulator.get("usage", {}),  # token 用量信息
        )

    return None  # 非 message_stop 事件不返回完整响应


def _tolerant_json_parse(text: str) -> dict[str, Any]:
    """容错 JSON 解析器，处理 LLM 生成的不规范 JSON。

    LLM 生成的工具调用参数 JSON 可能存在格式问题，本函数采用三级降级策略：
    1. 直接使用 json.loads 标准解析
    2. 修复常见问题（尾部逗号等）后重试
    3. 使用正则表达式暴力提取键值对（最后的兜底方案）

    Args:
        text: 需要解析的 JSON 文本（可能格式不规范）

    Returns:
        dict[str, Any]: 解析出的参数字典（任何解析阶段成功即返回）
    """
    try:
        return json.loads(text)  # 第一级：尝试标准 JSON 解析
    except json.JSONDecodeError:  # 标准解析失败
        pass  # 忽略异常，进入下一级策略

    # 第二级：尝试修复常见的 JSON 格式问题：尾部逗号和尾部数组逗号
    cleaned = re.sub(r",\s*}", "}", text)  # 移除对象末尾的多余逗号：{"a":1,} -> {"a":1}
    cleaned = re.sub(r",\s*]", "]", cleaned)  # 移除数组末尾的多余逗号：[1,2,] -> [1,2]
    try:
        return json.loads(cleaned)  # 用修复后的文本再次尝试解析
    except json.JSONDecodeError:  # 修复后仍然失败
        pass  # 忽略异常，进入最后一级兜底策略

    # 第三级（最后兜底）：使用正则表达式暴力提取 "key": value 格式的键值对
    result: dict[str, Any] = {}  # 初始化结果字典
    # 正则匹配 "word": "string" 或 "word": number 或 "word": bareword
    pattern = r'"(\w+)"\s*:\s*("[^"]*"|\d+\.?\d*|\w+)'  # 匹配键值对的正则模式
    for match in re.finditer(pattern, text):  # 遍历所有匹配的键值对
        key = match.group(1)  # 提取键名
        val = match.group(2)  # 提取值字符串
        if val.startswith('"'):  # 如果值是带引号的字符串
            val = val.strip('"')  # 去除首尾引号
        elif "." in val:  # 如果值包含小数点
            val = float(val)  # 按浮点数解析
        else:  # 如果值是不带小数点的数字
            val = int(val)  # 按整数解析
        result[key] = val  # 存入结果字典
    return result  # 返回正则提取的结果