"""Tests for the ReAct loop engine."""

import pytest
from src.agent.state import AgentState, SessionState, Message
from src.agent.stop_conditions import StopChecker


def test_agent_state_add_messages():
    state = AgentState()
    state.add_user_message("Hello")
    state.add_assistant_message("Hi!", tool_calls=None)
    state.add_tool_result("call_1", '{"result": 42}')

    assert len(state.messages) == 3
    assert state.messages[0].role == "user"
    assert state.messages[1].role == "assistant"
    assert state.messages[2].role == "tool"


def test_agent_state_duplicate_call_detection():
    state = AgentState()
    state.record_tool_call("web_search", {"query": "test"}, {"results": []})
    assert state.check_duplicate_call("web_search", {"query": "test"}) is True
    assert state.check_duplicate_call("web_search", {"query": "different"}) is False


def test_stop_checker_max_iterations():
    checker = StopChecker(max_iterations=5)
    state = AgentState()
    state.iteration_count = 5
    result = checker.check(state, elapsed_seconds=1)
    assert result is not None
    assert "max_iterations" in result


def test_stop_checker_timeout():
    checker = StopChecker(loop_timeout_seconds=10)
    state = AgentState()
    result = checker.check(state, elapsed_seconds=15)
    assert result is not None
    assert "timeout" in result


def test_stop_checker_continue():
    checker = StopChecker(max_iterations=10, loop_timeout_seconds=60)
    state = AgentState()
    state.iteration_count = 3
    result = checker.check(state, elapsed_seconds=5)
    assert result is None  # should continue


def test_stop_checker_completed_state():
    checker = StopChecker()
    state = AgentState()
    state.is_complete = True
    result = checker.check(state, elapsed_seconds=1)
    assert result is None  # already complete, no stop reason


def test_session_state_metrics():
    session = SessionState()
    session.add_metrics(input_tokens=100, output_tokens=50)
    session.add_metrics(input_tokens=200, output_tokens=75)
    assert session.metrics["total_input_tokens"] == 300
    assert session.metrics["total_output_tokens"] == 125
    assert session.metrics["total_iterations"] == 2


def test_message_to_dict():
    msg = Message(role="user", content="Hello")
    d = msg.to_dict()
    assert d == {"role": "user", "content": "Hello"}


def test_message_with_tool_call():
    msg = Message(
        role="assistant",
        content=None,
        tool_calls=[{"id": "call_1", "function": {"name": "test", "arguments": {}}}],
    )
    d = msg.to_dict()
    assert d["role"] == "assistant"
    assert "content" not in d  # None fields are omitted for clean API payloads
    assert len(d["tool_calls"]) == 1
