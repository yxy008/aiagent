"""上下文管理器 — 为每次 LLM 调用组装完整的提示词上下文。

负责构建系统提示词、格式化工具定义、组装消息列表以及格式化工具结果。
"""

import json
from typing import Any

from src.agent.state import Message  # Agent 消息数据结构
from src.llm.token_counter import count_message_tokens, count_tool_definitions_tokens  # Token 计数工具


# 系统提示词模板 — 定义 Agent 行为规则和工具调用的占位符
SYSTEM_PROMPT_TEMPLATE = """You are an enterprise AI Agent with access to a set of tools. Follow these rules:

1. When you need information you don't have, use the appropriate tool.
2. If multiple tools could help, choose the most specific one.
3. You may call multiple tools in parallel when their inputs don't depend on each other.
4. After receiving tool results, reason about them and decide if you need more information.
5. When you have enough information to fully answer the user, respond directly without tool calls.
6. If a tool returns an error, try an alternative approach or explain the limitation to the user.
7. NEVER guess tool results — always wait for actual observations.

{extra_instructions}

{tool_definitions}"""


class ContextManager:
    """为 ReAct 循环中的每次 LLM 调用组装完整提示词上下文。

    负责构建系统提示词、管理消息历史、控制 token 预算以及格式化工具调用结果。
    """

    def __init__(
        self,
        max_input_tokens: int = 100000,  # LLM 输入的最大 token 数量限制
        system_prompt_extra: str = "",  # 附加的系统提示词指令
    ):
        """初始化上下文管理器。

        参数:
            max_input_tokens: 输入上下文的最大 token 数，超过时进行截断
            system_prompt_extra: 额外注入系统提示词的补充指令
        """
        self.max_input_tokens = max_input_tokens
        self.system_prompt_extra = system_prompt_extra

    def build_tool_definitions_text(self, tools: list[dict[str, Any]]) -> str:
        """将工具定义列表格式化为清晰的文本块，用于嵌入系统提示词。

        参数:
            tools: 工具定义字典列表，每个字典包含 name、description、parameters 等字段

        返回:
            格式化的工具定义文本，如果没有工具则返回空字符串。
        """
        if not tools:
            return ""  # 无工具时返回空

        lines = ["Available tools:"]
        for tool in tools:
            name = tool.get("name", "unknown")  # 工具名称
            desc = tool.get("description", "No description")  # 工具描述
            # 兼容两种参数定义格式：parameters 或 input_schema
            params = tool.get("parameters", tool.get("input_schema", {}))
            properties = params.get("properties", {})  # 参数属性定义
            required = params.get("required", [])  # 必填参数列表

            lines.append(f"  - {name}: {desc}")
            if properties:
                for prop_name, prop_schema in properties.items():
                    req_mark = " (required)" if prop_name in required else ""  # 标记必填参数
                    prop_type = prop_schema.get("type", "string")  # 参数类型，默认 string
                    prop_desc = prop_schema.get("description", "")  # 参数描述
                    lines.append(f"      {prop_name}: {prop_type}{req_mark} — {prop_desc}")

        return "\n".join(lines)  # 拼接所有行为单个文本块

    def build_system_prompt(self, tools: list[dict[str, Any]]) -> str:
        """构建完整的系统提示词，包含工具定义和补充指令。

        参数:
            tools: 工具定义列表

        返回:
            完整的系统提示词字符串。
        """
        tool_text = self.build_tool_definitions_text(tools)
        # 使用自定义补充指令，或默认提示 Agent 主动使用工具
        extra = self.system_prompt_extra or (
            "Use tools proactively to gather accurate, up-to-date information."
        )
        return SYSTEM_PROMPT_TEMPLATE.format(
            extra_instructions=extra,
            tool_definitions=tool_text,
        )

    def assemble_messages(
        self,
        system_prompt: str,
        messages: list[Message],
        current_user_message: str,
    ) -> list[dict[str, Any]]:
        """组装发送给 LLM 的完整消息列表。

        结果结构：系统提示词 + 历史消息 + 当前用户消息。
        如果总 token 数超过 max_input_tokens，从最旧的非系统消息开始截断。

        参数:
            system_prompt: 系统提示词内容
            messages: 历史消息列表（包含工具调用和结果）
            current_user_message: 当前用户消息文本

        返回:
            组装完成的 LLM 消息列表。
        """
        # 消息列表以系统提示词开头
        result: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt}
        ]

        # 添加对话历史（已包含工具调用和工具结果）
        for msg in messages:
            result.append(msg.to_dict())  # 将 Message 对象转为 dict

        # 如果历史末尾不是当前用户消息，则追加（避免重复）
        if result[-1]["role"] != "user" or result[-1].get("content") != current_user_message:
            result.append({"role": "user", "content": current_user_message})

        # Token 截断：如果总 token 超出限制，从旧消息开始移除
        token_count = count_message_tokens(result)  # 计算当前 token 总数
        while token_count > self.max_input_tokens and len(result) > 2:
            # 移除最旧的非系统消息（索引 1，保留索引 0 的系统提示词）
            removed = result.pop(1)
            token_count = count_message_tokens(result)  # 重新计算 token

        return result

    def format_observation(
        self,
        tool_call_id: str,
        tool_name: str,
        result: Any,
        status: str = "success",  # 工具执行状态：success / error / timeout
        error: str | None = None,  # 错误信息（仅在 status 为 error 时使用）
    ) -> str:
        """将工具执行结果格式化为 LLM 可读的观察字符串。

        参数:
            tool_call_id: 工具调用的唯一标识
            tool_name: 工具名称
            result: 工具返回的结果数据
            status: 执行状态："success"、"error" 或 "timeout"
            error: 错误描述（仅在 error 状态下使用）

        返回:
            JSON 格式的观察结果字符串。
        """
        if status == "error":
            return json.dumps({
                "tool": tool_name,
                "status": "error",
                "error": error or "Unknown error",
            }, ensure_ascii=False, indent=2)  # ensure_ascii=False 保留中文
        elif status == "timeout":
            return json.dumps({
                "tool": tool_name,
                "status": "timeout",
                "message": "The tool did not complete in time.",
            }, ensure_ascii=False, indent=2)
        else:
            # 默认 success 状态
            return json.dumps({
                "tool": tool_name,
                "status": "success",
                "result": result,
            }, ensure_ascii=False, indent=2)