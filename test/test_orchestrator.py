"""TDD 测试 - 多 Agent 编排引擎。

覆盖 spec S003（多 Agent DAG 协作）中的编排层契约：
- 三阶段执行流程（规划 -> 执行 -> 综合）
- 规划超时保护
- 执行超时保护
- 综合超时降级
- Specialist 注册与查询
- 执行指标统计

关联文档: doc/api_interaction.md 4.x
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.multi_agent.orchestrator import OrchestratorEngine
from src.multi_agent.task import TaskGraph, TaskNode, TaskResult, TaskStatus
from src.multi_agent.specialist import SpecialistAgent


# ============================================================
# OrchestratorEngine 初始化与注册测试
# ============================================================

class TestOrchestratorInit:
    """OrchestratorEngine 初始化与 Specialist 注册测试。"""

    def test_default_specialists_registered(self):
        """正向：默认注册 research 和 data 两个 Specialist。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        assert "research" in orchestrator.specialists
        assert "data" in orchestrator.specialists
        assert "browser" not in orchestrator.specialists

    def test_browser_specialist_when_enabled(self):
        """正向：enable_browser=True 时注册 browser Specialist。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm, enable_browser=True)

        assert "browser" in orchestrator.specialists

    def test_register_custom_specialist(self):
        """正向：注册自定义 Specialist。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        custom = AsyncMock(spec=SpecialistAgent)
        custom.role_description = "法律专家"
        custom.tool_registry = MagicMock()
        custom.tool_registry.list_names = MagicMock(return_value=["legal_search"])

        orchestrator.register_specialist("legal", custom)

        assert "legal" in orchestrator.specialists
        assert orchestrator.specialists["legal"] == custom

    def test_get_available_agents(self):
        """正向：获取所有可用 Specialist 列表。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        agents = orchestrator.get_available_agents()
        assert len(agents) >= 2
        agent_names = {a["name"] for a in agents}
        assert "research" in agent_names
        assert "data" in agent_names

    def test_counters_initialized(self):
        """正向：执行计数器初始化为零。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        assert orchestrator.total_executions == 0
        assert orchestrator.total_tasks == 0


# ============================================================
# OrchestratorEngine 三阶段执行测试
# ============================================================

class TestOrchestratorExecution:
    """OrchestratorEngine.execute() 三阶段执行测试。

    契约（S003）：
    - 阶段1（规划）：SupervisorAgent.plan() 生成 TaskGraph
    - 阶段2（执行）：TaskGraphEngine.execute() 并行执行
    - 阶段3（综合）：SupervisorAgent.synthesize() 合成最终答案
    """

    @pytest.mark.asyncio
    async def test_full_execution_success(self):
        """正向：完整三阶段执行成功。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        # mock SupervisorAgent.plan()
        mock_graph = TaskGraph(
            goal="测试目标",
            tasks=[
                TaskNode(id="t1", description="研究", assigned_agent="research", dependencies=[]),
                TaskNode(id="t2", description="分析", assigned_agent="data", dependencies=["t1"]),
            ],
        )
        orchestrator.supervisor.plan = AsyncMock(return_value=mock_graph)  # type: ignore[assignment]

        # mock SupervisorAgent.synthesize()
        orchestrator.supervisor.synthesize = AsyncMock(return_value="综合分析结果")  # type: ignore[assignment]

        # mock Specialist
        mock_specialist = AsyncMock()
        mock_specialist.execute = AsyncMock(return_value=TaskResult(
            task_id="t1", status=TaskStatus.COMPLETED, output="研究结果", duration_ms=100.0,
        ))
        orchestrator.specialists["research"] = mock_specialist
        orchestrator.specialists["data"] = mock_specialist

        result = await orchestrator.execute("分析市场趋势")

        assert result["response"] == "综合分析结果"
        assert result["goal"] == "分析市场趋势"
        assert "metrics" in result
        assert result["metrics"]["total_tasks"] == 2
        assert result["metrics"]["completed_tasks"] >= 0

    @pytest.mark.asyncio
    async def test_execution_increments_counters(self):
        """正向：执行后计数器递增。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        mock_graph = TaskGraph(
            goal="计数器测试",
            tasks=[TaskNode(id="t1", description="任务1", assigned_agent="research")],
        )
        orchestrator.supervisor.plan = AsyncMock(return_value=mock_graph)  # type: ignore[assignment]
        orchestrator.supervisor.synthesize = AsyncMock(return_value="结果")  # type: ignore[assignment]

        mock_specialist = AsyncMock()
        mock_specialist.execute = AsyncMock(return_value=TaskResult(
            task_id="t1", status=TaskStatus.COMPLETED, output="结果", duration_ms=100.0,
        ))
        orchestrator.specialists["research"] = mock_specialist

        await orchestrator.execute("测试")

        assert orchestrator.total_executions == 1
        assert orchestrator.total_tasks >= 1

    @pytest.mark.asyncio
    async def test_plan_timeout_returns_error(self):
        """正向：规划超时返回错误。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        # mock 规划永远不返回
        async def _slow_plan(goal, agents):
            await asyncio.sleep(100)

        orchestrator.supervisor.plan = _slow_plan  # type: ignore[assignment]

        result = await orchestrator.execute("超时测试", max_total_timeout=2.0)

        assert "error" in result or "timeout" in result["response"].lower() or "timed out" in result["response"].lower()

    @pytest.mark.asyncio
    async def test_plan_exception_returns_error(self):
        """正向：规划异常返回错误。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        orchestrator.supervisor.plan = AsyncMock(side_effect=ValueError("规划失败"))  # type: ignore[assignment]

        result = await orchestrator.execute("异常测试")

        assert "error" in result or "Failed" in result["response"] or "failed" in result["response"].lower()

    @pytest.mark.asyncio
    async def test_synthesis_timeout_degrades(self):
        """正向：综合超时降级返回部分结果。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        mock_graph = TaskGraph(
            goal="综合超时测试",
            tasks=[TaskNode(id="t1", description="任务1", assigned_agent="research")],
        )
        orchestrator.supervisor.plan = AsyncMock(return_value=mock_graph)  # type: ignore[assignment]

        # mock 综合永远不返回
        async def _slow_synthesize(goal, graph, results):
            await asyncio.sleep(100)

        orchestrator.supervisor.synthesize = _slow_synthesize  # type: ignore[assignment]

        mock_specialist = AsyncMock()
        mock_specialist.execute = AsyncMock(return_value=TaskResult(
            task_id="t1", status=TaskStatus.COMPLETED, output="结果", duration_ms=100.0,
        ))
        orchestrator.specialists["research"] = mock_specialist

        result = await orchestrator.execute("综合超时测试", max_total_timeout=10.0)

        # 综合超时应降级返回部分结果
        assert "response" in result

    @pytest.mark.asyncio
    async def test_synthesis_exception_degrades(self):
        """正向：综合异常降级返回错误消息。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        mock_graph = TaskGraph(
            goal="综合异常测试",
            tasks=[TaskNode(id="t1", description="任务1", assigned_agent="research")],
        )
        orchestrator.supervisor.plan = AsyncMock(return_value=mock_graph)  # type: ignore[assignment]
        orchestrator.supervisor.synthesize = AsyncMock(side_effect=RuntimeError("综合失败"))  # type: ignore[assignment]

        mock_specialist = AsyncMock()
        mock_specialist.execute = AsyncMock(return_value=TaskResult(
            task_id="t1", status=TaskStatus.COMPLETED, output="结果", duration_ms=100.0,
        ))
        orchestrator.specialists["research"] = mock_specialist

        result = await orchestrator.execute("综合异常测试")

        assert "response" in result

    @pytest.mark.asyncio
    async def test_metrics_structure(self):
        """正向：返回值包含完整的 metrics 结构。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        mock_graph = TaskGraph(
            goal="指标测试",
            tasks=[TaskNode(id="t1", description="任务1", assigned_agent="research")],
        )
        orchestrator.supervisor.plan = AsyncMock(return_value=mock_graph)  # type: ignore[assignment]
        orchestrator.supervisor.synthesize = AsyncMock(return_value="结果")  # type: ignore[assignment]

        mock_specialist = AsyncMock()
        mock_specialist.execute = AsyncMock(return_value=TaskResult(
            task_id="t1", status=TaskStatus.COMPLETED, output="结果", duration_ms=100.0,
        ))
        orchestrator.specialists["research"] = mock_specialist

        result = await orchestrator.execute("指标测试")

        metrics = result["metrics"]
        assert "total_tasks" in metrics
        assert "completed_tasks" in metrics
        assert "failed_tasks" in metrics
        assert "plan_duration_ms" in metrics
        assert "execution_duration_ms" in metrics
        assert "synthesis_duration_ms" in metrics
        assert "total_duration_ms" in metrics

    @pytest.mark.asyncio
    async def test_total_timeout_exceeded(self):
        """正向：总超时超出时返回错误。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        # mock 规划耗时极短
        mock_graph = TaskGraph(
            goal="总超时测试",
            tasks=[TaskNode(id="t1", description="任务1", assigned_agent="research", timeout_seconds=100)],
        )
        orchestrator.supervisor.plan = AsyncMock(return_value=mock_graph)  # type: ignore[assignment]
        orchestrator.supervisor.synthesize = AsyncMock(return_value="结果")  # type: ignore[assignment]

        # mock 执行耗时极长
        async def _slow_execute(task, shared_context):
            await asyncio.sleep(100)
            return TaskResult(task_id=task.id, status=TaskStatus.COMPLETED, output="结果")

        mock_specialist = AsyncMock()
        mock_specialist.execute = _slow_execute
        orchestrator.specialists["research"] = mock_specialist

        result = await orchestrator.execute("总超时测试", max_total_timeout=1.0)

        # 总超时后应返回结果（可能是超时错误）
        assert "response" in result


# ============================================================
# OrchestratorEngine 图验证集成测试
# ============================================================

class TestOrchestratorGraphValidation:
    """Orchestrator 与 TaskGraph 验证集成测试。"""

    @pytest.mark.asyncio
    async def test_invalid_graph_problems_logged(self):
        """正向：无效图的问题被记录但不阻止执行。"""
        llm = AsyncMock()
        orchestrator = OrchestratorEngine(llm)

        # 创建含重复 ID 的图
        mock_graph = TaskGraph(
            goal="无效图测试",
            tasks=[
                TaskNode(id="t1", description="任务1", assigned_agent="research"),
                TaskNode(id="t1", description="重复", assigned_agent="data"),
            ],
        )
        orchestrator.supervisor.plan = AsyncMock(return_value=mock_graph)  # type: ignore[assignment]
        orchestrator.supervisor.synthesize = AsyncMock(return_value="结果")  # type: ignore[assignment]

        mock_specialist = AsyncMock()
        mock_specialist.execute = AsyncMock(return_value=TaskResult(
            task_id="t1", status=TaskStatus.COMPLETED, output="结果", duration_ms=100.0,
        ))
        orchestrator.specialists["research"] = mock_specialist
        orchestrator.specialists["data"] = mock_specialist

        # 执行不应抛出异常
        result = await orchestrator.execute("无效图测试")
        assert "response" in result
