"""Token 计数工具模块 —— 提供基于启发式算法的 token 数量估算。

本模块使用字符数 / 4 的启发式规则来估算英文文本的 token 数量。
对于生产环境精确计数，应使用 tiktoken（OpenAI）或 Anthropic 官方 tokenizer。
这里提供了三个函数，分别用于估算纯文本、消息列表和工具定义的 token 数。
"""

from typing import Any  # 导入 Any 类型


def estimate_tokens(text: str) -> int:
    """快速估算一段文本的 token 数量。

    使用启发式规则：英文文本每个 token 大约对应 4 个字符。
    这是一个粗略的 fallback 方法；提供者应优先使用其官方 tokenizer。

    Args:
        text: 需要估算 token 数的文本

    Returns:
        int: 估算的 token 数量
    """
    return len(text) // 4  # 字符数除以 4 作为 token 估算值（整数除法）


def count_message_tokens(messages: list[dict[str, Any]], provider: str = "openai") -> int:
    """估算一组消息的总 token 数量。

    遍历每条消息，根据内容类型分别计算 token 数：
    - 字符串内容：直接使用字符估算
    - 列表内容（如 Anthropic content block）：按 block 类型分别处理
    - 每条消息额外加 4 个 token 作为消息框架开销

    Args:
        messages: 消息列表，每条消息包含 role 和 content 字段
        provider: 提供者标识（"openai" 或 "anthropic"），当前使用相同的估算策略

    Returns:
        int: 估算的消息总 token 数
    """
    total = 0  # 累计 token 总数
    for msg in messages:  # 遍历每条消息
        content = msg.get("content", "")  # 获取消息内容，默认为空字符串
        if isinstance(content, str):  # 如果内容是纯字符串（OpenAI 格式）
            total += estimate_tokens(content)  # 直接估算字符串的 token 数
        elif isinstance(content, list):  # 如果内容是列表（Anthropic content block 格式）
            for block in content:  # 遍历每个 content block
                if isinstance(block, dict):  # 确保 block 是字典类型
                    if block.get("type") == "text":  # 文本类型的 block
                        total += estimate_tokens(block.get("text", ""))  # 估算文本 token 数
                    elif block.get("type") == "tool_use":  # 工具调用类型的 block
                        total += 50  # 工具调用结构本身大约消耗 50 个 token（近似开销）
                    elif block.get("type") == "tool_result":  # 工具结果类型的 block
                        total += estimate_tokens(str(block.get("content", "")))  # 估算结果文本的 token 数

        # 每条消息的框架开销（role 标记等），大约 4 个 token
        total += 4  # 累加消息框架 token 开销
    return total  # 返回估算的 token 总数


def count_tool_definitions_tokens(tools: list[dict[str, Any]], provider: str = "openai") -> int:
    """估算工具定义列表在系统提示中消耗的 token 数量。

    每条工具定义包含名称、描述和参数 schema，这些都计入 token 消耗。

    Args:
        tools: 工具定义列表
        provider: 提供者标识（"openai" 或 "anthropic"），影响参数字段名的读取

    Returns:
        int: 估算的工具定义 token 总数
    """
    total = 0  # 累计 token 总数
    for tool in tools:  # 遍历每个工具定义
        name = tool.get("name", "")  # 工具名称
        desc = tool.get("description", "")  # 工具描述
        # 获取参数 schema：OpenAI 用 "parameters"，Anthropic 用 "input_schema"
        params = str(tool.get("parameters", tool.get("input_schema", {})))  # 兼容两种格式的参数字段名
        total += estimate_tokens(name + desc + params) + 10  # 估算内容 token 数 + 每条工具定义的框架开销（约 10 token）
    return total  # 返回估算的 token 总数