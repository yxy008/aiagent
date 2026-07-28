"""上下文管理器 ContextManager 的单元测试。"""

import json

import pytest

from src.agent.state import Message
from src.memory.context_manager import ContextManager, SYSTEM_PROMPT_TEMPLATE


# ============================================================================
# 测试辅助函数和常量
# ============================================================================

def make_tool_def(name="test_tool", description="测试工具的描述"):
    """快速构造一个工具定义字典。"""
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "查询参数",
                },
            },
            "required": ["query"],
        },
    }


def make_message(role="user", content="你好"):
    """快速构造一个 Message 对象。"""
    return Message(role=role, content=content)


# ============================================================================
# TestBuildSystemPrompt
# ============================================================================

class TestBuildSystemPrompt:
    """测试系统提示词构建功能。"""

    def test_contains_tool_name_and_description(self):
        """系统提示词应包含工具的名称和描述信息。"""
        cm = ContextManager()
        tools = [make_tool_def("web_search", "搜索互联网内容")]
        prompt = cm.build_system_prompt(tools)

        assert "web_search" in prompt
        assert "搜索互联网内容" in prompt

    def test_contains_react_instructions(self):
        """系统提示词应包含 ReAct 推理-行动循环的核心指令。"""
        cm = ContextManager()
        prompt = cm.build_system_prompt([make_tool_def()])

        # 系统提示词模板中包含工具和推理相关关键词
        assert "tool" in prompt.lower() or "工具" in prompt
        assert "information" in prompt.lower() or "推理" in prompt or "思考" in prompt

    def test_multiple_tools_rendered(self):
        """多条工具定义应全部出现在系统提示词中。"""
        cm = ContextManager()
        tools = [
            make_tool_def("calculator", "执行数学计算"),
            make_tool_def("web_search", "搜索互联网"),
            make_tool_def("file_reader", "读取文件内容"),
        ]
        prompt = cm.build_system_prompt(tools)

        assert "calculator" in prompt
        assert "web_search" in prompt
        assert "file_reader" in prompt

    def test_empty_tools_list_works(self):
        """空工具列表不应导致异常，且返回有效的系统提示词。"""
        cm = ContextManager()
        prompt = cm.build_system_prompt([])

        # 仍然是一个非空的系统提示词
        assert isinstance(prompt, str)
        assert len(prompt) > 0
        # 不应包含 "Available tools:" 部分
        assert "Available tools:" not in prompt

    def test_system_prompt_extra_appended(self):
        """自定义 system_prompt_extra 应被注入到系统提示词中。"""
        custom_instruction = "始终使用中文回答用户问题。"
        cm = ContextManager(system_prompt_extra=custom_instruction)
        prompt = cm.build_system_prompt([make_tool_def()])

        assert custom_instruction in prompt


# ============================================================================
# TestAssembleMessages
# ============================================================================

class TestAssembleMessages:
    """测试消息列表组装功能。"""

    def test_basic_system_and_user(self):
        """基本场景：system + user 应产生两条消息，角色正确。"""
        cm = ContextManager()
        system_prompt = "你是一个有用的助手。"
        user_text = "今天天气怎么样？"

        result = cm.assemble_messages(
            system_prompt=system_prompt,
            messages=[],
            current_user_message=user_text,
        )

        assert len(result) == 2
        assert result[0]["role"] == "system"
        assert result[0]["content"] == system_prompt
        assert result[1]["role"] == "user"
        assert result[1]["content"] == user_text

    def test_with_history_messages(self):
        """带历史消息：system + 2 条 history + user 应产生 4 条消息。"""
        cm = ContextManager()
        system_prompt = "系统提示"
        history = [
            make_message("user", "第一个问题"),
            make_message("assistant", "第一个回答"),
        ]
        user_text = "第二个问题"

        result = cm.assemble_messages(
            system_prompt=system_prompt,
            messages=history,
            current_user_message=user_text,
        )

        assert len(result) == 4
        assert result[0]["role"] == "system"
        assert result[1]["role"] == "user"
        assert result[1]["content"] == "第一个问题"
        assert result[2]["role"] == "assistant"
        assert result[2]["content"] == "第一个回答"
        assert result[3]["role"] == "user"
        assert result[3]["content"] == "第二个问题"

    def test_system_message_always_first(self):
        """system 消息应始终位于消息列表第一位。"""
        cm = ContextManager()
        history = [
            make_message("user", "历史问题1"),
            make_message("assistant", "历史回答1"),
            make_message("user", "历史问题2"),
        ]

        result = cm.assemble_messages(
            system_prompt="系统提示",
            messages=history,
            current_user_message="当前问题",
        )

        assert result[0]["role"] == "system"

    def test_user_message_always_last(self):
        """当前用户消息应始终位于消息列表最后。"""
        cm = ContextManager()
        history = [
            make_message("user", "历史问题"),
            make_message("assistant", "历史回答"),
        ]
        user_text = "当前用户问题"

        result = cm.assemble_messages(
            system_prompt="系统提示",
            messages=history,
            current_user_message=user_text,
        )

        assert result[-1]["role"] == "user"
        assert result[-1]["content"] == user_text

    def test_current_user_not_duplicated(self):
        """如果历史末尾已经是相同的用户消息，不应重复追加。"""
        cm = ContextManager()
        user_text = "同一个问题"
        history = [make_message("user", user_text)]

        result = cm.assemble_messages(
            system_prompt="系统提示",
            messages=history,
            current_user_message=user_text,
        )

        # 不应重复，所以只有 system + 1 条历史 user = 2 条
        assert len(result) == 2

    def test_truncation_when_exceeds_token_limit(self):
        """超出 max_input_tokens 时，应从旧的非 system 消息开始截断。"""
        # 设置很小的 token 上限，使截断容易触发
        cm = ContextManager(max_input_tokens=20)
        # 使用较短的 system prompt，让剩余 token 可以容纳部分历史
        system_prompt = "sys"
        # 构造多条历史消息，每条消息约消耗 len(content)//4 + 4 个 token
        # 例如 "msg-NNNNNNNN" 约 12//4+4=7 tokens，多条累加后很易超出 20
        history = [
            make_message("user", "msg-" + "x" * 30),   # 约 34/4+4=12 tokens
            make_message("assistant", "msg-" + "x" * 30),  # 约 12 tokens
            make_message("user", "msg-" + "x" * 30),   # 约 12 tokens
        ]
        user_text = "当前问题"

        result = cm.assemble_messages(
            system_prompt=system_prompt,
            messages=history,
            current_user_message=user_text,
        )

        # system 消息必须保留
        assert result[0]["role"] == "system"
        assert result[0]["content"] == system_prompt
        # 当前用户消息必须在最后
        assert result[-1]["role"] == "user"
        assert result[-1]["content"] == user_text
        # 由于截断，消息总数应小于原始的 5 条（1 system + 3 history + 1 user）
        assert len(result) < 5

    def test_truncation_preserves_at_least_system_and_user(self):
        """即使 token 限制极小，也应至少保留 system 和 user 两条消息。"""
        # 极端情况：max_input_tokens=1
        cm = ContextManager(max_input_tokens=1)
        system_prompt = "sys"
        history = [make_message("user", "很长的历史消息" * 10)]
        user_text = "问题"

        result = cm.assemble_messages(
            system_prompt=system_prompt,
            messages=history,
            current_user_message=user_text,
        )

        # 至少保留 system + user
        assert len(result) >= 2
        assert result[0]["role"] == "system"
        assert result[-1]["role"] == "user"


# ============================================================================
# TestBuildToolDefinitionsText
# ============================================================================

class TestBuildToolDefinitionsText:
    """测试工具定义文本格式化功能。"""

    def test_single_tool_renders_name_and_description(self):
        """单个工具应正确渲染名称和描述。"""
        cm = ContextManager()
        tools = [make_tool_def("calculator", "执行数学计算")]

        text = cm.build_tool_definitions_text(tools)

        assert "calculator" in text
        assert "执行数学计算" in text

    def test_multiple_tools_separated(self):
        """多个工具定义之间应有换行或其他分隔。"""
        cm = ContextManager()
        tools = [
            make_tool_def("tool_a", "工具 A"),
            make_tool_def("tool_b", "工具 B"),
            make_tool_def("tool_c", "工具 C"),
        ]

        text = cm.build_tool_definitions_text(tools)

        # 三个工具名称都应出现
        assert "tool_a" in text
        assert "tool_b" in text
        assert "tool_c" in text
        # 至少包含换行作为分隔
        assert "\n" in text

    def test_empty_tools_returns_empty_string(self):
        """空工具列表应返回空字符串。"""
        cm = ContextManager()
        text = cm.build_tool_definitions_text([])
        assert text == ""

    def test_tool_without_parameters_works(self):
        """无参数定义的工具也能正常渲染。"""
        cm = ContextManager()
        tool = {
            "name": "simple_tool",
            "description": "一个无参数的工具",
        }
        text = cm.build_tool_definitions_text([tool])

        assert "simple_tool" in text
        assert "一个无参数的工具" in text

    def test_tool_renders_required_parameter(self):
        """必填参数应带有必填标记。"""
        cm = ContextManager()
        tools = [make_tool_def("search", "搜索工具")]

        text = cm.build_tool_definitions_text(tools)

        # 参数 query 被标记为必填
        assert "query" in text
        assert "required" in text or "必填" in text

    def test_tool_uses_input_schema_fallback(self):
        """当无 parameters 字段时，应回退使用 input_schema。"""
        cm = ContextManager()
        tool = {
            "name": "anthropic_tool",
            "description": "Anthropic 风格工具",
            "input_schema": {
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "输入提示",
                    },
                },
                "required": ["prompt"],
            },
        }
        text = cm.build_tool_definitions_text([tool])

        assert "anthropic_tool" in text
        assert "prompt" in text


# ============================================================================
# TestFormatObservation
# ============================================================================

class TestFormatObservation:
    """测试工具执行结果格式化功能。"""

    def test_success_result_contains_tool_name_and_result(self):
        """成功结果应包含 tool_name 和 result 字段。"""
        cm = ContextManager()
        observation = cm.format_observation(
            tool_call_id="call_001",
            tool_name="calculator",
            result="42",
        )

        data = json.loads(observation)
        assert data["tool"] == "calculator"
        assert data["status"] == "success"
        assert data["result"] == "42"

    def test_error_result_contains_error_info(self):
        """错误结果应包含 error 信息和 error 状态。"""
        cm = ContextManager()
        observation = cm.format_observation(
            tool_call_id="call_002",
            tool_name="web_search",
            result=None,
            status="error",
            error="网络连接超时",
        )

        data = json.loads(observation)
        assert data["tool"] == "web_search"
        assert data["status"] == "error"
        assert data["error"] == "网络连接超时"

    def test_none_result_handled(self):
        """result 为 None 时也能正常格式化为 JSON。"""
        cm = ContextManager()
        observation = cm.format_observation(
            tool_call_id="call_003",
            tool_name="empty_tool",
            result=None,
        )

        data = json.loads(observation)
        assert data["tool"] == "empty_tool"
        assert data["status"] == "success"
        assert data["result"] is None

    def test_timeout_status(self):
        """timeout 状态应生成包含超时信息的 JSON。"""
        cm = ContextManager()
        observation = cm.format_observation(
            tool_call_id="call_004",
            tool_name="slow_tool",
            result=None,
            status="timeout",
        )

        data = json.loads(observation)
        assert data["tool"] == "slow_tool"
        assert data["status"] == "timeout"
        assert "time" in data.get("message", "").lower()

    def test_error_without_message_uses_default(self):
        """error 状态未提供错误消息时，应使用默认错误信息。"""
        cm = ContextManager()
        observation = cm.format_observation(
            tool_call_id="call_005",
            tool_name="failing_tool",
            result=None,
            status="error",
        )

        data = json.loads(observation)
        assert data["tool"] == "failing_tool"
        assert data["status"] == "error"
        assert "error" in data
        assert len(data["error"]) > 0

    def test_long_result_serialized_correctly(self):
        """超长结果（>500 字符）应能正确序列化为 JSON。"""
        cm = ContextManager()
        long_result = "数据" * 300  # 约 600 字符

        observation = cm.format_observation(
            tool_call_id="call_006",
            tool_name="data_fetcher",
            result=long_result,
        )

        # 确保是合法的 JSON
        data = json.loads(observation)
        assert data["tool"] == "data_fetcher"
        assert data["status"] == "success"
        # 超长结果完整保留在 JSON 中
        assert data["result"] == long_result

    def test_result_is_json_parseable(self):
        """所有 format_observation 的输出都应是合法的 JSON 字符串。"""
        cm = ContextManager()

        # 测试各种状态组合
        observations = [
            cm.format_observation("id1", "tool_a", "result", status="success"),
            cm.format_observation("id2", "tool_b", None, status="error", error="出错了"),
            cm.format_observation("id3", "tool_c", None, status="timeout"),
        ]

        for obs in observations:
            parsed = json.loads(obs)
            assert isinstance(parsed, dict)
            assert "tool" in parsed
            assert "status" in parsed

    def test_dict_result_serialized(self):
        """result 为字典时也应正确序列化。"""
        cm = ContextManager()
        result_dict = {"items": [1, 2, 3], "total": 3}

        observation = cm.format_observation(
            tool_call_id="call_007",
            tool_name="search",
            result=result_dict,
        )

        data = json.loads(observation)
        assert data["tool"] == "search"
        assert data["status"] == "success"
        assert data["result"] == result_dict


# ============================================================================
# TestContextManagerInit
# ============================================================================

class TestContextManagerInit:
    """测试 ContextManager 初始化行为。"""

    def test_default_values(self):
        """默认参数应正确设置。"""
        cm = ContextManager()
        assert cm.max_input_tokens == 100000
        assert cm.system_prompt_extra == ""

    def test_custom_max_input_tokens(self):
        """自定义 max_input_tokens 应被正确保存。"""
        cm = ContextManager(max_input_tokens=50000)
        assert cm.max_input_tokens == 50000

    def test_custom_system_prompt_extra(self):
        """自定义 system_prompt_extra 应被正确保存。"""
        extra = "请使用正式的语气。"
        cm = ContextManager(system_prompt_extra=extra)
        assert cm.system_prompt_extra == extra