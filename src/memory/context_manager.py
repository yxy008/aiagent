"""上下文管理器 — 为每次 LLM 调用组装完整的提示词上下文。

负责构建系统提示词、格式化工具定义、组装消息列表以及格式化工具结果。
"""

import json
from typing import Any

from src.agent.state import Message  # Agent 消息数据结构
from src.llm.token_counter import count_message_tokens, count_tool_definitions_tokens  # Token 计数工具


# 系统提示词模板 — 定义 Agent 行为规则和工具调用的占位符
SYSTEM_PROMPT_TEMPLATE = """你是强大的AI助手，可以使用工具自动化解决问题。

## 工作流程

每次收到用户问题后，你必须：
1. 简要分析任务，识别关键概念和待查询要素
2. 判断是否需要调用工具获取信息
3. 如需工具，通过 tool_calls 调用对应工具（不要在文本中描述调用，必须通过 tool_calls 机制调用）
4. 根据工具返回结果，继续推理或给出最终回答

## 思考格式

在调用工具前，先输出简要思考：
- 关键概念: 识别任务核心概念
- 待查要素: 列出需要获取的信息
- 推理: 决定使用哪个工具、为什么
- 计划: 当前一步的执行计划

## 重要规则

- 必须通过 tool_calls 调用工具，不要只在文本中说"使用XX工具"
- 每次只计划一步，调用必要的工具
- 已获得的信息不要重复查询
- 信息足够时直接给出最终回答，不再调用工具
- 用中文思考和输出
- 不要对未知信息做假设，确保信息来自工具返回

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

        lines = ["可用工具:"]
        for tool in tools:
            name = tool.get("name", "unknown")
            desc = tool.get("description", "无描述")
            params = tool.get("parameters", tool.get("input_schema", {}))
            properties = params.get("properties", {})
            required = params.get("required", [])

            lines.append(f"  - {name}: {desc}")
            if properties:
                for prop_name, prop_schema in properties.items():
                    req_mark = " (必填)" if prop_name in required else ""
                    prop_type = prop_schema.get("type", "string")
                    prop_desc = prop_schema.get("description", "")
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
            "主动使用工具收集准确、最新的信息来回答用户问题。"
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
            msg_dict = msg.to_dict()
            # 过滤掉不属于 LLM API 的字段
            msg_dict.pop("rounds", None)
            msg_dict.pop("system_prompt", None)
            # 修复 tool_calls 格式：OpenAI API 要求每项包含 id、type，且 arguments 为 JSON 字符串
            if "tool_calls" in msg_dict and msg_dict["tool_calls"]:
                valid_tool_calls = []
                for tc in msg_dict["tool_calls"]:
                    if isinstance(tc, dict) and "function" in tc:
                        func = tc["function"]
                        # arguments 必须是 JSON 字符串
                        args = func.get("arguments", {})
                        if isinstance(args, dict):
                            import json
                            args = json.dumps(args, ensure_ascii=False)
                        valid_tool_calls.append({
                            "id": tc.get("id", f"call_{func.get('name', 'unknown')}"),
                            "type": "function",
                            "function": {
                                "name": func.get("name", ""),
                                "arguments": args,
                            },
                        })
                if valid_tool_calls:
                    msg_dict["tool_calls"] = valid_tool_calls
                    # OpenAI API 要求 assistant 的 tool_calls 后必须跟 tool 角色消息
                    # 从 tool_calls 中提取摘要，构造对应的 tool 消息
                    result.append(msg_dict)
                    for tc in valid_tool_calls:
                        tc_id = tc["id"]
                        tc_name = tc["function"]["name"]
                        # 从原始 tool_calls 数据中查找结果摘要
                        summary = ""
                        for tc_raw in msg.tool_calls or []:
                            if isinstance(tc_raw, dict):
                                raw_name = tc_raw.get("function", {}).get("name", "")
                                if raw_name == tc_name:
                                    summary = tc_raw.get("result_summary", "") or tc_raw.get("error", "") or "工具已执行"
                                    break
                        result.append({
                            "role": "tool",
                            "tool_call_id": tc_id,
                            "content": summary or f"工具 {tc_name} 已执行",
                        })
                    continue  # 已经 append 过 msg_dict，跳过下面的 append
                else:
                    msg_dict.pop("tool_calls", None)
            elif "tool_calls" in msg_dict:
                msg_dict.pop("tool_calls", None)
            result.append(msg_dict)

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