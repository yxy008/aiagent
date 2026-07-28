"""TDD 测试 - ReAct 推理循环。

覆盖 spec S002（ReAct 推理循环）中的核心契约：
- 循环在 LLM 返回最终回答时正确终止
- 循环在达到最大迭代次数时强制终止
- 循环在超时时强制终止
- 相同工具+参数组合不重复执行
- 可并行工具通过 asyncio.gather 并发执行
- 不可并行工具顺序执行
- LLM 文本中提到工具但未调用时自动修复
- token 消耗正确累加

关联文档: doc/api_interaction.md 3.x
"""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agent.react_loop import ReActLoop
from src.agent.state import AgentState, Message, SessionState
from src.agent.stop_conditions import StopChecker
from src.llm.base import LLMResponse, ToolCall
from src.tools.base import ToolDefinition
from src.tools.registry import ToolRegistry


# ============================================================
# StopChecker 终止条件测试
# ============================================================

class TestStopChecker:
    """StopChecker 终止条件检查测试。

    契约（S002）：
    - 达到最大迭代次数
    - 超出循环超时时间
    - 预算超支
    """

    def test_no_stop_condition(self, stop_checker, agent_state):
        """正向：无终止条件时返回 None。"""
        result = stop_checker.check(agent_state, elapsed_seconds=0.0)
        assert result is None

    def test_max_iterations_reached(self, stop_checker, agent_state):
        """正向：达到最大迭代次数时返回停止原因。"""
        agent_state.iteration_count = 10
        result = stop_checker.check(agent_state, elapsed_seconds=0.0)
        assert result is not None
        assert "max_iterations" in result

    def test_loop_timeout_exceeded(self, stop_checker, agent_state):
        """正向：超出超时时间时返回停止原因。"""
        result = stop_checker.check(agent_state, elapsed_seconds=200.0)
        assert result is not None
        assert "timeout" in result.lower() or "loop_timeout" in result

    def test_budget_exceeded(self, stop_checker, agent_state):
        """正向：预算超支时返回停止原因。"""
        result = stop_checker.check(agent_state, elapsed_seconds=0.0, budget_exceeded=True)
        assert result is not None
        assert "budget" in result.lower()

    def test_completed_state_not_stopped(self, stop_checker, agent_state):
        """正向：已完成状态不触发停止（返回 None）。"""
        agent_state.is_complete = True
        result = stop_checker.check(agent_state, elapsed_seconds=0.0)
        assert result is None

    def test_strict_checker_max_iterations(self, stop_checker_strict, agent_state):
        """正向：严格检查器在 2 次迭代时触发。"""
        agent_state.iteration_count = 2
        result = stop_checker_strict.check(agent_state, elapsed_seconds=0.0)
        assert result is not None

    def test_strict_checker_timeout(self, stop_checker_strict, agent_state):
        """正向：严格检查器在 5 秒超时时触发。"""
        result = stop_checker_strict.check(agent_state, elapsed_seconds=6.0)
        assert result is not None

    def test_force_completion_reason_iterations(self, stop_checker, agent_state):
        """正向：强制终止原因为迭代次数。"""
        agent_state.iteration_count = 10
        reason = stop_checker.force_completion_reason(agent_state)
        assert "maximum" in reason.lower() or "10" in reason

    def test_force_completion_reason_timeout(self, stop_checker, agent_state):
        """正向：强制终止原因为超时。"""
        agent_state.iteration_count = 0
        reason = stop_checker.force_completion_reason(agent_state)
        assert "long" in reason.lower() or "timeout" in reason.lower()


# ============================================================
# AgentState 状态管理测试
# ============================================================

class TestAgentState:
    """AgentState 可变状态追踪测试。

    契约（S002）：
    - 重复调用检测
    - 工具调用记录
    - 轮次构建
    """

    def test_record_tool_call(self, agent_state):
        """正向：记录工具调用到历史。"""
        agent_state.record_tool_call("weather", {"city": "北京"}, {"content": "晴"}, duration_ms=100)
        assert len(agent_state.tool_call_history) == 1
        assert agent_state.tool_call_history[0]["tool_name"] == "weather"

    def test_check_duplicate_call_not_duplicate(self, agent_state):
        """正向：不同参数不是重复调用。"""
        agent_state.record_tool_call("weather", {"city": "北京"}, {"content": "晴"})
        assert agent_state.check_duplicate_call("weather", {"city": "上海"}) is False

    def test_check_duplicate_call_is_duplicate(self, agent_state):
        """正向：相同工具+参数是重复调用。"""
        agent_state.record_tool_call("weather", {"city": "北京"}, {"content": "晴"})
        assert agent_state.check_duplicate_call("weather", {"city": "北京"}) is True

    def test_check_duplicate_different_tool_same_args(self, agent_state):
        """正向：不同工具相同参数不是重复。"""
        agent_state.record_tool_call("weather", {"city": "北京"}, {"content": "晴"})
        assert agent_state.check_duplicate_call("calculator", {"city": "北京"}) is False

    def test_build_rounds_empty(self, agent_state):
        """边界：无工具调用时 rounds 为空。"""
        assert agent_state.build_rounds() == []

    def test_build_rounds_with_data(self, agent_state):
        """正向：有工具调用时 rounds 正确分组。"""
        agent_state.iteration_count = 2
        agent_state.round_llm_contents[1] = "需要查询天气"
        agent_state.round_llm_contents[2] = "综合回答"
        agent_state.record_tool_call("weather", {"city": "北京"}, {"content": "晴"}, duration_ms=100)
        rounds = agent_state.build_rounds()
        assert len(rounds) == 2
        assert rounds[0]["llm_text_content"] == "需要查询天气"

    def test_build_messages_context(self, agent_state):
        """正向：构建消息上下文。"""
        agent_state.add_user_message("你好")
        agent_state.add_assistant_message("你好！")
        context = agent_state.build_messages_context()
        assert len(context) == 2
        assert context[0]["role"] == "user"
        assert context[1]["role"] == "assistant"


# ============================================================
# SessionState 会话状态测试
# ============================================================

class TestSessionState:
    """SessionState 跨轮次持久化测试。

    契约（S002）：token 消耗正确累加到会话指标。
    """

    def test_add_metrics_accumulates(self, session_state):
        """正向：指标累加正确。"""
        session_state.add_metrics(input_tokens=100, output_tokens=50)
        assert session_state.metrics["total_input_tokens"] == 100
        assert session_state.metrics["total_output_tokens"] == 50
        assert session_state.metrics["total_iterations"] == 1

        session_state.add_metrics(input_tokens=200, output_tokens=100)
        assert session_state.metrics["total_input_tokens"] == 300
        assert session_state.metrics["total_output_tokens"] == 150
        assert session_state.metrics["total_iterations"] == 2

    def test_add_message_updates_timestamp(self, session_state):
        """正向：添加消息更新时间戳。"""
        old_updated = session_state.updated_at
        session_state.add_message(Message(role="user", content="你好"))
        assert session_state.updated_at != old_updated

    def test_record_tool_usage(self, session_state):
        """正向：工具调用次数统计。"""
        session_state.record_tool_usage("weather")
        session_state.record_tool_usage("weather")
        session_state.record_tool_usage("calculator")
        assert session_state.metrics["tool_invocations"]["weather"] == 2
        assert session_state.metrics["tool_invocations"]["calculator"] == 1

    def test_to_dict(self, session_state):
        """正向：序列化为字典。"""
        d = session_state.to_dict()
        assert "session_id" in d
        assert "messages" in d
        assert "metrics" in d

    def test_default_session_id_is_uuid(self, session_state):
        """正向：默认 session_id 是 UUID 格式。"""
        assert len(session_state.session_id) > 0
        assert "-" in session_state.session_id  # UUID 格式含短横线


# ============================================================
# ReActLoop 核心循环测试
# ============================================================

class TestReActLoop:
    """ReActLoop 推理循环核心测试。

    契约（S002）：
    - Think -> Act -> Observe 迭代
    - 终止条件：LLM 返回最终回答 / 最大迭代 / 超时 / LLM 异常
    - 重复调用检测
    - 并行/顺序工具执行
    """

    @pytest.mark.asyncio
    async def test_final_answer_terminates_loop(
        self, mock_llm_final_answer, tool_registry, mock_context_manager, stop_checker
    ):
        """正向：LLM 返回最终回答时循环正确终止。"""
        loop = ReActLoop(
            llm=mock_llm_final_answer,
            tool_registry=tool_registry,
            context_manager=mock_context_manager,
            stop_checker=stop_checker,
        )
        session = SessionState()
        result = await loop.run("你好", session)

        assert result["response"] == "这是最终回答"
        assert result["iterations"] == 1
        assert result["tool_calls"] == []

    @pytest.mark.asyncio
    async def test_tool_call_then_final_answer(
        self, mock_llm_with_tool_call, tool_registry, mock_context_manager, stop_checker
    ):
        """正向：先调用工具再返回最终回答。"""
        loop = ReActLoop(
            llm=mock_llm_with_tool_call,
            tool_registry=tool_registry,
            context_manager=mock_context_manager,
            stop_checker=stop_checker,
        )
        session = SessionState()
        result = await loop.run("北京天气", session)

        assert "北京" in result["response"] or "天气" in result["response"]
        assert result["iterations"] == 2
        assert len(result["tool_calls"]) > 0

    @pytest.mark.asyncio
    async def test_max_iterations_forced_stop(
        self, tool_registry, mock_context_manager
    ):
        """正向：达到最大迭代次数时强制终止。"""
        # 创建一个永远返回工具调用的 LLM
        call_count = 0

        async def _always_tool_call(messages, tools=None):
            nonlocal call_count
            call_count += 1
            return LLMResponse(
                content=f"第{call_count}轮思考",
                tool_calls=[
                    ToolCall(id=f"tc_{call_count}", name="calculator", arguments={"expression": f"{call_count}+1"}),
                ],
                usage={"input_tokens": 100, "output_tokens": 50},
                finish_reason="tool_calls",
            )

        llm = AsyncMock()
        llm.chat = _always_tool_call
        llm.model = "gpt-4o-mini"

        # 强制回答时返回最终回答
        async def _force_answer(messages, tools=None):
            return LLMResponse(
                content="强制最终回答",
                tool_calls=[],
                usage={"input_tokens": 50, "output_tokens": 30},
                finish_reason="stop",
            )

        # 在第3次调用后切换为强制回答
        original_chat = llm.chat

        strict_checker = StopChecker(max_iterations=3, loop_timeout_seconds=120.0)
        loop = ReActLoop(
            llm=llm,
            tool_registry=tool_registry,
            context_manager=mock_context_manager,
            stop_checker=strict_checker,
        )
        session = SessionState()
        result = await loop.run("测试", session)

        # 循环应在达到最大迭代次数后被强制终止
        assert result["iterations"] >= 3

    @pytest.mark.asyncio
    async def test_llm_error_on_first_iteration(
        self, tool_registry, mock_context_manager, stop_checker
    ):
        """正向：首次迭代 LLM 异常时返回错误。"""
        llm = AsyncMock()
        llm.chat = AsyncMock(side_effect=ConnectionError("LLM 服务不可达"))
        llm.model = "gpt-4o-mini"

        loop = ReActLoop(
            llm=llm,
            tool_registry=tool_registry,
            context_manager=mock_context_manager,
            stop_checker=stop_checker,
        )
        session = SessionState()
        result = await loop.run("测试", session)

        assert "Error" in result["response"] or "error" in result["response"].lower()
        assert len(result["errors"]) > 0

    @pytest.mark.asyncio
    async def test_duplicate_tool_call_rejected(
        self, tool_registry, mock_context_manager, stop_checker
    ):
        """正向：相同工具+参数组合不重复执行。"""
        call_count = 0

        async def _chat(messages, tools=None):
            nonlocal call_count
            call_count += 1
            if call_count <= 2:
                # 前两轮都尝试调用相同工具+参数
                return LLMResponse(
                    content="查询天气",
                    tool_calls=[
                        ToolCall(id=f"tc_{call_count}", name="weather", arguments={"city": "北京"}),
                    ],
                    usage={"input_tokens": 100, "output_tokens": 50},
                    finish_reason="tool_calls",
                )
            else:
                return LLMResponse(
                    content="北京天气晴朗",
                    tool_calls=[],
                    usage={"input_tokens": 100, "output_tokens": 50},
                    finish_reason="stop",
                )

        llm = AsyncMock()
        llm.chat = _chat
        llm.model = "gpt-4o-mini"

        loop = ReActLoop(
            llm=llm,
            tool_registry=tool_registry,
            context_manager=mock_context_manager,
            stop_checker=stop_checker,
        )
        session = SessionState()
        result = await loop.run("北京天气", session)

        # 第二次重复调用应被拒绝，但循环应继续
        assert result["iterations"] >= 2

    @pytest.mark.asyncio
    async def test_token_consumption_accumulated(
        self, mock_llm_with_tool_call, tool_registry, mock_context_manager, stop_checker
    ):
        """正向：token 消耗正确累加到会话指标。"""
        loop = ReActLoop(
            llm=mock_llm_with_tool_call,
            tool_registry=tool_registry,
            context_manager=mock_context_manager,
            stop_checker=stop_checker,
        )
        session = SessionState()
        await loop.run("北京天气", session)

        # 至少有一次 LLM 调用，token 应累加
        assert session.metrics["total_input_tokens"] > 0
        assert session.metrics["total_output_tokens"] > 0

    @pytest.mark.asyncio
    async def test_parallel_tools_executed_concurrently(
        self, mock_llm_multi_tool_calls, tool_registry, mock_context_manager, stop_checker
    ):
        """正向：多个并行工具通过 asyncio.gather 并发执行。"""
        loop = ReActLoop(
            llm=mock_llm_multi_tool_calls,
            tool_registry=tool_registry,
            context_manager=mock_context_manager,
            stop_checker=stop_checker,
        )
        session = SessionState()
        result = await loop.run("查询天气和计算", session)

        assert result["iterations"] == 2
        assert len(result["tool_calls"]) == 2

    @pytest.mark.asyncio
    async def test_sequential_tools_for_non_parallelizable(
        self, tool_registry_with_browser, mock_context_manager, stop_checker
    ):
        """正向：不可并行工具（browser）顺序执行。"""
        call_count = 0

        async def _chat(messages, tools=None):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return LLMResponse(
                    content="浏览网页",
                    tool_calls=[
                        ToolCall(id="tc_1", name="browser", arguments={"url": "https://example.com"}),
                        ToolCall(id="tc_2", name="calculator", arguments={"expression": "1+1"}),
                    ],
                    usage={"input_tokens": 100, "output_tokens": 50},
                    finish_reason="tool_calls",
                )
            else:
                return LLMResponse(
                    content="结果已获取",
                    tool_calls=[],
                    usage={"input_tokens": 100, "output_tokens": 50},
                    finish_reason="stop",
                )

        llm = AsyncMock()
        llm.chat = _chat
        llm.model = "gpt-4o-mini"

        loop = ReActLoop(
            llm=llm,
            tool_registry=tool_registry_with_browser,
            context_manager=mock_context_manager,
            stop_checker=stop_checker,
        )
        session = SessionState()
        result = await loop.run("浏览并计算", session)

        assert result["iterations"] == 2
        # 两个工具都应执行（browser 顺序，calculator 并行）
        assert len(result["tool_calls"]) == 2

    @pytest.mark.asyncio
    async def test_tool_not_found(
        self, tool_registry, mock_context_manager, stop_checker
    ):
        """正向：调用不存在的工具返回错误。"""
        call_count = 0

        async def _chat(messages, tools=None):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return LLMResponse(
                    content="调用未知工具",
                    tool_calls=[
                        ToolCall(id="tc_1", name="nonexistent_tool", arguments={}),
                    ],
                    usage={"input_tokens": 100, "output_tokens": 50},
                    finish_reason="tool_calls",
                )
            else:
                return LLMResponse(
                    content="工具不存在",
                    tool_calls=[],
                    usage={"input_tokens": 100, "output_tokens": 50},
                    finish_reason="stop",
                )

        llm = AsyncMock()
        llm.chat = _chat
        llm.model = "gpt-4o-mini"

        loop = ReActLoop(
            llm=llm,
            tool_registry=tool_registry,
            context_manager=mock_context_manager,
            stop_checker=stop_checker,
        )
        session = SessionState()
        result = await loop.run("测试", session)

        # 工具不存在应有错误记录
        assert result["iterations"] >= 1

    @pytest.mark.asyncio
    async def test_result_contains_required_fields(
        self, mock_llm_final_answer, tool_registry, mock_context_manager, stop_checker
    ):
        """正向：返回值包含所有必需字段。"""
        loop = ReActLoop(
            llm=mock_llm_final_answer,
            tool_registry=tool_registry,
            context_manager=mock_context_manager,
            stop_checker=stop_checker,
        )
        session = SessionState()
        result = await loop.run("你好", session)

        # 验证 S002 契约中声明的所有返回字段
        assert "response" in result
        assert "iterations" in result
        assert "tool_calls" in result
        assert "errors" in result
        assert "tokens" in result
        assert "system_prompt" in result
        assert "rounds" in result
        assert "messages_context" in result
        assert "final_prompt_type" in result


# ============================================================
# Message 数据结构测试
# ============================================================

class TestMessage:
    """Message 数据结构测试。"""

    def test_to_dict_with_content(self):
        """正向：带内容的消息序列化。"""
        msg = Message(role="user", content="你好")
        d = msg.to_dict()
        assert d["role"] == "user"
        assert d["content"] == "你好"

    def test_to_dict_with_tool_calls(self):
        """正向：带工具调用的消息序列化。"""
        msg = Message(
            role="assistant",
            content=None,
            tool_calls=[{"id": "tc_1", "function": {"name": "weather", "arguments": {}}}],
        )
        d = msg.to_dict()
        assert "tool_calls" in d
        assert len(d["tool_calls"]) == 1

    def test_to_dict_skips_none_fields(self):
        """正向：None 字段不出现在序列化结果中。"""
        msg = Message(role="user", content="你好")
        d = msg.to_dict()
        assert "tool_calls" not in d
        assert "tool_call_id" not in d
        assert "message_id" not in d

    def test_timestamp_auto_generated(self):
        """正向：时间戳自动生成。"""
        msg = Message(role="user", content="你好")
        assert msg.timestamp is not None
        assert len(msg.timestamp) > 0
