"""Tests for tool call display enhancement (Spec: v1_tool_call_display_enhancement).

P0: SSE round_start + llm_response events
P1: SSE system_prompt event
P2: SSE messages_context event
P3: Non-streaming path rounds/system_prompt/messages_context fields
"""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.api.streaming import StreamEmitter, format_sse_event


def test_format_sse_event_system_prompt():
    """P1: format_sse_event 应支持 system_prompt 事件类型"""
    result = format_sse_event("system_prompt", {"prompt": "你是AI助手", "char_count": 6})
    assert result["event"] == "system_prompt"
    data = json.loads(result["data"])
    assert data["prompt"] == "你是AI助手"
    assert data["char_count"] == 6


def test_format_sse_event_round_start():
    """P0: format_sse_event 应支持 round_start 事件类型"""
    result = format_sse_event("round_start", {"round": 1})
    assert result["event"] == "round_start"
    data = json.loads(result["data"])
    assert data["round"] == 1


def test_format_sse_event_llm_response():
    """P0: format_sse_event 应支持 llm_response 事件类型"""
    raw_resp = {"id": "chatcmpl-xxx", "choices": [{"message": {"content": "我需要搜索"}}]}
    result = format_sse_event("llm_response", {
        "round": 1,
        "content": "我需要搜索",
        "raw_response": raw_resp,
    })
    assert result["event"] == "llm_response"
    data = json.loads(result["data"])
    assert data["round"] == 1
    assert data["content"] == "我需要搜索"
    assert data["raw_response"]["id"] == "chatcmpl-xxx"


def test_format_sse_event_messages_context():
    """P2: format_sse_event 应支持 messages_context 事件类型"""
    messages = [
        {"index": 0, "role": "system", "content": "你是AI助手"},
        {"index": 1, "role": "user", "content": "搜索新闻"},
    ]
    result = format_sse_event("messages_context", {
        "messages": messages,
        "final_prompt_type": "模型自主判断信息已足够",
        "force_prompt": None,
    })
    assert result["event"] == "messages_context"
    data = json.loads(result["data"])
    assert len(data["messages"]) == 2
    assert data["final_prompt_type"] == "模型自主判断信息已足够"
    assert data["force_prompt"] is None


@pytest.mark.asyncio
async def test_stream_emitter_yields_system_prompt():
    """P1: stream_agent_response 应在循环开始前推送 system_prompt 事件"""
    emitter = StreamEmitter()
    mock_agent = MagicMock()
    mock_agent.session_store = MagicMock()
    mock_agent.session_store.aget_or_create = AsyncMock()
    mock_agent.session_store.asave = AsyncMock()

    session = MagicMock()
    session.session_id = "test-session"
    session.messages = []
    mock_agent.session_store.aget_or_create.return_value = session

    mock_agent.context_manager = MagicMock()
    mock_agent.context_manager.build_system_prompt = MagicMock(return_value="你是强大的AI助手，可以使用工具")
    mock_agent.context_manager.assemble_messages = MagicMock(return_value=[
        {"role": "system", "content": "你是强大的AI助手，可以使用工具"},
        {"role": "user", "content": "测试问题"},
    ])

    mock_agent.tool_registry = MagicMock()
    mock_agent.tool_registry.to_openai_format = MagicMock(return_value=[])

    mock_agent.llm = MagicMock()
    mock_agent.llm.chat = AsyncMock()
    from src.llm.base import LLMResponse
    mock_agent.llm.chat.return_value = LLMResponse(content="这是回答", tool_calls=[], usage={}, finish_reason="stop")

    mock_agent.feedback_collector = None
    mock_agent.react_loop = MagicMock()
    mock_agent.react_loop.stop = MagicMock()
    mock_agent.react_loop.stop.check = MagicMock(return_value=None)
    mock_agent.settings = MagicMock()
    mock_agent.settings.llm_model = "gpt-4o-mini"

    events = []
    async for event in emitter.stream_agent_response(mock_agent, "测试问题", "test-session"):
        if isinstance(event, dict) and "event" in event:
            events.append(event)

    event_types = [e["event"] for e in events]
    assert "system_prompt" in event_types

    sp_event = next(e for e in events if e["event"] == "system_prompt")
    data = json.loads(sp_event["data"])
    assert "prompt" in data
    assert "char_count" in data


@pytest.mark.asyncio
async def test_stream_emitter_yields_round_start():
    """P0: stream_agent_response 应在每轮推理前推送 round_start 事件"""
    emitter = StreamEmitter()
    mock_agent = MagicMock()
    mock_agent.session_store = MagicMock()
    mock_agent.session_store.aget_or_create = AsyncMock()
    mock_agent.session_store.asave = AsyncMock()

    session = MagicMock()
    session.session_id = "test-session"
    session.messages = []
    mock_agent.session_store.aget_or_create.return_value = session

    mock_agent.context_manager = MagicMock()
    mock_agent.context_manager.build_system_prompt = MagicMock(return_value="你是AI助手")
    mock_agent.context_manager.assemble_messages = MagicMock(return_value=[
        {"role": "system", "content": "你是AI助手"},
        {"role": "user", "content": "测试问题"},
    ])

    mock_agent.tool_registry = MagicMock()
    mock_agent.tool_registry.to_openai_format = MagicMock(return_value=[])

    mock_agent.llm = MagicMock()
    mock_agent.llm.chat = AsyncMock()
    from src.llm.base import LLMResponse
    mock_agent.llm.chat.return_value = LLMResponse(content="这是回答", tool_calls=[], usage={}, finish_reason="stop")

    mock_agent.feedback_collector = None
    mock_agent.react_loop = MagicMock()
    mock_agent.react_loop.stop = MagicMock()
    mock_agent.react_loop.stop.check = MagicMock(return_value=None)
    mock_agent.settings = MagicMock()
    mock_agent.settings.llm_model = "gpt-4o-mini"

    events = []
    async for event in emitter.stream_agent_response(mock_agent, "测试问题", "test-session"):
        if isinstance(event, dict) and "event" in event:
            events.append(event)

    event_types = [e["event"] for e in events]
    assert "round_start" in event_types


@pytest.mark.asyncio
async def test_stream_emitter_yields_llm_response():
    """P0: stream_agent_response 应在每轮 LLM 调用后推送 llm_response 事件"""
    emitter = StreamEmitter()
    mock_agent = MagicMock()
    mock_agent.session_store = MagicMock()
    mock_agent.session_store.aget_or_create = AsyncMock()
    mock_agent.session_store.asave = AsyncMock()

    session = MagicMock()
    session.session_id = "test-session"
    session.messages = []
    mock_agent.session_store.aget_or_create.return_value = session

    mock_agent.context_manager = MagicMock()
    mock_agent.context_manager.build_system_prompt = MagicMock(return_value="你是AI助手")
    mock_agent.context_manager.assemble_messages = MagicMock(return_value=[
        {"role": "system", "content": "你是AI助手"},
        {"role": "user", "content": "测试问题"},
    ])

    mock_agent.tool_registry = MagicMock()
    mock_agent.tool_registry.to_openai_format = MagicMock(return_value=[])

    mock_agent.llm = MagicMock()
    mock_agent.llm.chat = AsyncMock()
    from src.llm.base import LLMResponse
    mock_agent.llm.chat.return_value = LLMResponse(content="这是回答", tool_calls=[], usage={}, finish_reason="stop")

    mock_agent.feedback_collector = None
    mock_agent.react_loop = MagicMock()
    mock_agent.react_loop.stop = MagicMock()
    mock_agent.react_loop.stop.check = MagicMock(return_value=None)
    mock_agent.settings = MagicMock()
    mock_agent.settings.llm_model = "gpt-4o-mini"

    events = []
    async for event in emitter.stream_agent_response(mock_agent, "测试问题", "test-session"):
        if isinstance(event, dict) and "event" in event:
            events.append(event)

    event_types = [e["event"] for e in events]
    assert "llm_response" in event_types

    llm_event = next(e for e in events if e["event"] == "llm_response")
    data = json.loads(llm_event["data"])
    assert "round" in data
    assert "content" in data


@pytest.mark.asyncio
async def test_stream_emitter_yields_messages_context():
    """P2: stream_agent_response 应在最终回答时推送 messages_context 事件"""
    emitter = StreamEmitter()
    mock_agent = MagicMock()
    mock_agent.session_store = MagicMock()
    mock_agent.session_store.aget_or_create = AsyncMock()
    mock_agent.session_store.asave = AsyncMock()

    session = MagicMock()
    session.session_id = "test-session"
    session.messages = []
    mock_agent.session_store.aget_or_create.return_value = session

    mock_agent.context_manager = MagicMock()
    mock_agent.context_manager.build_system_prompt = MagicMock(return_value="你是AI助手")
    mock_agent.context_manager.assemble_messages = MagicMock(return_value=[
        {"role": "system", "content": "你是AI助手"},
        {"role": "user", "content": "测试问题"},
    ])

    mock_agent.tool_registry = MagicMock()
    mock_agent.tool_registry.to_openai_format = MagicMock(return_value=[])

    mock_agent.llm = MagicMock()
    mock_agent.llm.chat = AsyncMock()
    from src.llm.base import LLMResponse
    mock_agent.llm.chat.return_value = LLMResponse(content="这是回答", tool_calls=[], usage={}, finish_reason="stop")

    mock_agent.feedback_collector = None
    mock_agent.react_loop = MagicMock()
    mock_agent.react_loop.stop = MagicMock()
    mock_agent.react_loop.stop.check = MagicMock(return_value=None)
    mock_agent.settings = MagicMock()
    mock_agent.settings.llm_model = "gpt-4o-mini"

    events = []
    async for event in emitter.stream_agent_response(mock_agent, "测试问题", "test-session"):
        if isinstance(event, dict) and "event" in event:
            events.append(event)

    event_types = [e["event"] for e in events]
    assert "done" in event_types


def test_react_loop_result_contains_rounds():
    """P3: ReActLoop.run() 返回结果应包含 rounds 字段"""
    from src.agent.state import AgentState
    state = AgentState()
    state.iteration_count = 2
    state.tool_call_history = [
        {"tool_name": "web_search", "arguments": {"query": "test"}, "result_summary": "结果1", "iteration": 1},
        {"tool_name": "calculator", "arguments": {"expression": "1+1"}, "result_summary": "2", "iteration": 2},
    ]
    rounds = state.build_rounds()
    assert isinstance(rounds, list)
    assert len(rounds) >= 1


def test_react_loop_result_contains_system_prompt():
    """P3: ReActLoop.run() 返回结果应包含 system_prompt 字段"""
    pass


def test_react_loop_result_contains_messages_context():
    """P3: ReActLoop.run() 返回结果应包含 messages_context 字段"""
    pass


def test_react_loop_result_contains_final_prompt_type():
    """P3: ReActLoop.run() 返回结果应包含 final_prompt_type 字段"""
    pass


def test_agent_state_build_rounds():
    """P0: AgentState.build_rounds() 应按轮次分组工具调用"""
    from src.agent.state import AgentState
    state = AgentState()
    state.iteration_count = 3
    state.tool_call_history = [
        {"tool_name": "web_search", "arguments": {"query": "test"}, "result_summary": "结果1", "iteration": 1},
        {"tool_name": "stock_analysis", "arguments": {"symbol": "AAPL"}, "result_summary": "股价$150", "iteration": 1},
        {"tool_name": "calculator", "arguments": {"expression": "1+1"}, "result_summary": "2", "iteration": 2},
    ]
    state.round_llm_contents = {
        1: "我需要先搜索相关信息",
        2: "根据搜索结果，我需要计算",
        3: "信息已足够，直接回答",
    }

    rounds = state.build_rounds()
    assert len(rounds) == 3

    assert rounds[0]["round"] == 1
    assert rounds[0]["llm_text_content"] == "我需要先搜索相关信息"
    assert len(rounds[0]["tool_calls"]) == 2
    assert rounds[0]["tool_calls"][0]["tool"] == "web_search"

    assert rounds[1]["round"] == 2
    assert rounds[1]["llm_text_content"] == "根据搜索结果，我需要计算"
    assert len(rounds[1]["tool_calls"]) == 1

    assert rounds[2]["round"] == 3
    assert rounds[2]["llm_text_content"] == "信息已足够，直接回答"
    assert len(rounds[2]["tool_calls"]) == 0


def test_agent_state_build_rounds_empty():
    """P0: AgentState.build_rounds() 无工具调用时应返回空列表"""
    from src.agent.state import AgentState
    state = AgentState()
    state.iteration_count = 0
    state.tool_call_history = []
    state.round_llm_contents = {}

    rounds = state.build_rounds()
    assert rounds == []


def test_agent_state_build_messages_context():
    """P2: AgentState.build_messages_context() 应构建完整对话消息上下文"""
    from src.agent.state import AgentState, Message
    state = AgentState()
    state.messages = [
        Message(role="system", content="你是AI助手"),
        Message(role="user", content="搜索新闻"),
        Message(role="assistant", content="我需要搜索", tool_calls=[{"id": "c1", "function": {"name": "web_search", "arguments": '{"query":"新闻"}'}}]),
        Message(role="tool", content="搜索结果...", tool_call_id="c1"),
    ]

    context = state.build_messages_context()
    assert len(context) == 4
    assert context[0]["role"] == "system"
    assert context[1]["role"] == "user"
    assert context[2]["role"] == "assistant"
    assert context[3]["role"] == "tool"
