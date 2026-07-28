"""TDD 测试共享 fixtures。

提供所有测试用例共用的 mock 对象、工厂函数和配置。
"""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agent.state import AgentState, Message, SessionState
from src.agent.stop_conditions import StopChecker
from src.llm.base import LLMResponse, ToolCall
from src.multi_agent.task import TaskGraph, TaskNode, TaskResult, TaskStatus
from src.multi_agent.task_graph import TaskGraphEngine
from src.tools.base import ToolDefinition
from src.tools.registry import ToolRegistry


# ========== 异步事件循环 fixture ==========

@pytest.fixture(scope="session")
def event_loop():
    """为所有异步测试提供统一的事件循环。"""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# ========== 工具相关 fixtures ==========

@pytest.fixture
def mock_tool_handler():
    """创建一个 mock 异步工具处理器。"""
    async def _handler(**kwargs: Any) -> dict[str, Any]:
        return {"content": f"mock result for {kwargs}"}
    return _handler


@pytest.fixture
def calculator_tool_def(mock_tool_handler):
    """创建一个模拟计算器工具定义。"""
    return ToolDefinition(
        name="calculator",
        description="执行数学计算",
        parameters={
            "type": "object",
            "properties": {
                "expression": {"type": "string", "description": "数学表达式"}
            },
            "required": ["expression"],
        },
        handler=mock_tool_handler,
        metadata={
            "category": "compute",
            "display_name": "计算器",
            "description_zh": "执行数学计算",
            "category_zh": "计算",
            "parallelizable": True,
            "timeout_ms": 5000,
            "max_retries": 1,
        },
    )


@pytest.fixture
def weather_tool_def(mock_tool_handler):
    """创建一个模拟天气工具定义。"""
    return ToolDefinition(
        name="weather",
        description="查询天气信息",
        parameters={
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "城市名称"}
            },
            "required": ["city"],
        },
        handler=mock_tool_handler,
        metadata={
            "category": "life",
            "display_name": "天气查询",
            "description_zh": "查询天气信息",
            "category_zh": "生活服务",
            "parallelizable": True,
        },
    )


@pytest.fixture
def browser_tool_def(mock_tool_handler):
    """创建一个模拟浏览器工具定义（不可并行）。"""
    return ToolDefinition(
        name="browser",
        description="自动化浏览网页",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "网页 URL"}
            },
            "required": ["url"],
        },
        handler=mock_tool_handler,
        metadata={
            "category": "automation",
            "display_name": "浏览器",
            "description_zh": "自动化浏览网页",
            "category_zh": "自动化",
            "parallelizable": False,
        },
    )


@pytest.fixture
def tool_registry(calculator_tool_def, weather_tool_def):
    """创建包含两个工具的注册表。"""
    registry = ToolRegistry()
    registry.register(calculator_tool_def)
    registry.register(weather_tool_def)
    return registry


@pytest.fixture
def tool_registry_with_browser(calculator_tool_def, weather_tool_def, browser_tool_def):
    """创建包含三个工具的注册表（含不可并行工具）。"""
    registry = ToolRegistry()
    registry.register(calculator_tool_def)
    registry.register(weather_tool_def)
    registry.register(browser_tool_def)
    return registry


# ========== LLM mock fixtures ==========

@pytest.fixture
def mock_llm_final_answer():
    """创建一个直接返回最终回答的 mock LLM。"""
    llm = AsyncMock()
    llm.chat = AsyncMock(return_value=LLMResponse(
        content="这是最终回答",
        tool_calls=[],
        usage={"input_tokens": 100, "output_tokens": 50},
        finish_reason="stop",
    ))
    llm.model = "gpt-4o-mini"
    return llm


@pytest.fixture
def mock_llm_with_tool_call():
    """创建一个返回工具调用的 mock LLM（第一轮调用工具，第二轮给出最终回答）。"""
    call_count = 0

    async def _chat(messages, tools=None):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # 第一轮：返回工具调用
            return LLMResponse(
                content="让我查询天气",
                tool_calls=[
                    ToolCall(id="tc_1", name="weather", arguments={"city": "北京"}),
                ],
                usage={"input_tokens": 200, "output_tokens": 80},
                finish_reason="tool_calls",
            )
        else:
            # 第二轮：返回最终回答
            return LLMResponse(
                content="北京今天天气晴朗，气温25度",
                tool_calls=[],
                usage={"input_tokens": 300, "output_tokens": 100},
                finish_reason="stop",
            )

    llm = AsyncMock()
    llm.chat = _chat
    llm.model = "gpt-4o-mini"
    return llm


@pytest.fixture
def mock_llm_multi_tool_calls():
    """创建一个返回多个并行工具调用的 mock LLM。"""
    call_count = 0

    async def _chat(messages, tools=None):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return LLMResponse(
                content="同时查询天气和计算",
                tool_calls=[
                    ToolCall(id="tc_1", name="weather", arguments={"city": "北京"}),
                    ToolCall(id="tc_2", name="calculator", arguments={"expression": "2+3"}),
                ],
                usage={"input_tokens": 200, "output_tokens": 80},
                finish_reason="tool_calls",
            )
        else:
            return LLMResponse(
                content="北京天气晴朗，2+3=5",
                tool_calls=[],
                usage={"input_tokens": 300, "output_tokens": 100},
                finish_reason="stop",
            )

    llm = AsyncMock()
    llm.chat = _chat
    llm.model = "gpt-4o-mini"
    return llm


# ========== Agent 状态 fixtures ==========

@pytest.fixture
def agent_state():
    """创建一个空的 AgentState 实例。"""
    return AgentState()


@pytest.fixture
def session_state():
    """创建一个空的 SessionState 实例。"""
    return SessionState()


@pytest.fixture
def stop_checker():
    """创建默认配置的 StopChecker 实例。"""
    return StopChecker(max_iterations=10, loop_timeout_seconds=120.0)


@pytest.fixture
def stop_checker_strict():
    """创建严格限制的 StopChecker（最大2次迭代，5秒超时）。"""
    return StopChecker(max_iterations=2, loop_timeout_seconds=5.0)


# ========== 多 Agent DAG fixtures ==========

@pytest.fixture
def simple_dag():
    """创建一个简单的线性 DAG：t1 -> t2 -> t3。"""
    return TaskGraph(
        goal="测试目标",
        tasks=[
            TaskNode(id="t1", description="任务1", assigned_agent="research", dependencies=[]),
            TaskNode(id="t2", description="任务2", assigned_agent="data", dependencies=["t1"]),
            TaskNode(id="t3", description="任务3", assigned_agent="research", dependencies=["t2"]),
        ],
    )


@pytest.fixture
def parallel_dag():
    """创建一个含并行任务的 DAG：t1和t2并行 -> t3依赖两者。"""
    return TaskGraph(
        goal="并行测试目标",
        tasks=[
            TaskNode(id="t1", description="研究任务", assigned_agent="research", dependencies=[]),
            TaskNode(id="t2", description="数据任务", assigned_agent="data", dependencies=[]),
            TaskNode(id="t3", description="综合任务", assigned_agent="research", dependencies=["t1", "t2"]),
        ],
    )


@pytest.fixture
def cyclic_dag():
    """创建一个含环路的 DAG：t1 -> t2 -> t3 -> t1。"""
    return TaskGraph(
        goal="环路测试",
        tasks=[
            TaskNode(id="t1", description="任务1", assigned_agent="research", dependencies=["t3"]),
            TaskNode(id="t2", description="任务2", assigned_agent="data", dependencies=["t1"]),
            TaskNode(id="t3", description="任务3", assigned_agent="research", dependencies=["t2"]),
        ],
    )


@pytest.fixture
def duplicate_id_dag():
    """创建一个含重复 ID 的 DAG。"""
    return TaskGraph(
        goal="重复ID测试",
        tasks=[
            TaskNode(id="t1", description="任务1", assigned_agent="research", dependencies=[]),
            TaskNode(id="t1", description="任务1重复", assigned_agent="data", dependencies=[]),
        ],
    )


@pytest.fixture
def missing_dep_dag():
    """创建一个含缺失依赖的 DAG。"""
    return TaskGraph(
        goal="缺失依赖测试",
        tasks=[
            TaskNode(id="t1", description="任务1", assigned_agent="research", dependencies=["t_nonexistent"]),
        ],
    )


@pytest.fixture
def deep_dag():
    """创建一个深度超过限制的 DAG（4层，max_depth=3）。"""
    return TaskGraph(
        goal="深度测试",
        max_depth=3,
        tasks=[
            TaskNode(id="t1", description="任务1", assigned_agent="research", dependencies=[]),
            TaskNode(id="t2", description="任务2", assigned_agent="data", dependencies=["t1"]),
            TaskNode(id="t3", description="任务3", assigned_agent="research", dependencies=["t2"]),
            TaskNode(id="t4", description="任务4", assigned_agent="data", dependencies=["t3"]),
        ],
    )


@pytest.fixture
def graph_engine():
    """创建 TaskGraphEngine 实例。"""
    return TaskGraphEngine()


# ========== Mock Specialist fixtures ==========

@pytest.fixture
def mock_specialist():
    """创建一个 mock SpecialistAgent。"""
    specialist = AsyncMock()
    specialist.role_description = "mock specialist"
    specialist.tool_registry = ToolRegistry()
    specialist.tool_registry.list_names = MagicMock(return_value=["mock_tool"])

    async def _execute(task, shared_context):
        return TaskResult(
            task_id=task.id,
            status=TaskStatus.COMPLETED,
            output=f"mock output for {task.id}",
            duration_ms=100.0,
        )

    specialist.execute = _execute
    return specialist


@pytest.fixture
def mock_failing_specialist():
    """创建一个总是失败的 mock SpecialistAgent。"""
    specialist = AsyncMock()
    specialist.role_description = "failing specialist"
    specialist.tool_registry = ToolRegistry()
    specialist.tool_registry.list_names = MagicMock(return_value=[])

    async def _execute(task, shared_context):
        raise RuntimeError("specialist execution failed")

    specialist.execute = _execute
    return specialist


@pytest.fixture
def mock_timeout_specialist():
    """创建一个总是超时的 mock SpecialistAgent。"""
    specialist = AsyncMock()
    specialist.role_description = "timeout specialist"
    specialist.tool_registry = ToolRegistry()
    specialist.tool_registry.list_names = MagicMock(return_value=[])

    async def _execute(task, shared_context):
        await asyncio.sleep(10)  # 永远不会在超时内完成
        return TaskResult(task_id=task.id, status=TaskStatus.COMPLETED, output="never")

    specialist.execute = _execute
    return specialist


# ========== Context Manager fixture ==========

@pytest.fixture
def mock_context_manager():
    """创建 mock ContextManager。"""
    cm = MagicMock()
    cm.build_system_prompt = MagicMock(return_value="You are a helpful assistant.")
    cm.assemble_messages = MagicMock(return_value=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "test message"},
    ])
    cm.format_observation = MagicMock(
        side_effect=lambda tool_call_id, tool_name, result, status="success", error=None:
        f"Tool {tool_name} returned: {result}" if result else f"Tool {tool_name} error: {error}"
    )
    return cm
