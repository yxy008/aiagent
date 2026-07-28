"""TDD 测试 - DAG 任务图验证与拓扑分层。

覆盖 spec S003（多 Agent DAG 协作）中的核心契约：
- TaskGraph 验证：重复 ID / 缺失依赖 / 环路检测（DFS 三色标记法）/ 深度限制
- TaskGraphEngine 拓扑分层：Kahn 算法
- 上下文注入：上游结果注入下游 input_context
- 任务执行：并行/顺序/超时/重试

关联文档: doc/api_interaction.md 4.x
"""

import asyncio
from unittest.mock import AsyncMock

import pytest

from src.multi_agent.task import TaskGraph, TaskNode, TaskResult, TaskStatus
from src.multi_agent.task_graph import TaskGraphEngine


# ============================================================
# TaskGraph 验证测试
# ============================================================

class TestTaskGraphValidation:
    """TaskGraph.validate() 验证测试。

    契约（S003）：
    - 重复 ID 检测
    - 缺失依赖检测
    - 环路检测（DFS 三色标记法）
    - 深度限制检查
    """

    def test_valid_graph_no_problems(self, simple_dag):
        """正向：合法 DAG 验证通过，返回空列表。"""
        problems = simple_dag.validate()
        assert problems == []

    def test_valid_graph_is_valid(self, simple_dag):
        """正向：合法 DAG 的 is_valid() 返回 True。"""
        assert simple_dag.is_valid() is True

    def test_duplicate_id_detected(self, duplicate_id_dag):
        """负向：重复 ID 应被检测到。"""
        problems = duplicate_id_dag.validate()
        assert len(problems) > 0
        assert any("Duplicate" in p for p in problems)

    def test_missing_dependency_detected(self, missing_dep_dag):
        """负向：缺失依赖应被检测到。"""
        problems = missing_dep_dag.validate()
        assert len(problems) > 0
        assert any("unknown task" in p for p in problems)

    def test_cycle_detected(self, cyclic_dag):
        """负向：环路应被 DFS 三色标记法检测到。"""
        problems = cyclic_dag.validate()
        assert len(problems) > 0
        assert any("Cycle" in p for p in problems)

    def test_depth_exceeds_limit(self):
        """负向：深度超过限制应被检测到。"""
        graph = TaskGraph(
            goal="深度测试",
            max_depth=3,
            tasks=[
                TaskNode(id="t1", description="任务1", assigned_agent="research", dependencies=[]),
                TaskNode(id="t2", description="任务2", assigned_agent="data", dependencies=["t1"]),
                TaskNode(id="t3", description="任务3", assigned_agent="research", dependencies=["t2"]),
                TaskNode(id="t4", description="任务4", assigned_agent="data", dependencies=["t3"]),
                TaskNode(id="t5", description="任务5", assigned_agent="research", dependencies=["t4"]),
            ],
        )
        problems = graph.validate()
        assert len(problems) > 0
        assert any("depth" in p.lower() or "exceeds" in p.lower() for p in problems)

    def test_empty_graph_is_valid(self):
        """边界：空图应通过验证。"""
        graph = TaskGraph(goal="空目标", tasks=[])
        assert graph.is_valid() is True

    def test_single_task_graph_is_valid(self):
        """边界：单任务图应通过验证。"""
        graph = TaskGraph(
            goal="单任务",
            tasks=[TaskNode(id="t1", description="任务1", assigned_agent="research")],
        )
        assert graph.is_valid() is True

    def test_self_dependency_detected(self):
        """负向：自依赖（任务依赖自身）应被检测为环路。"""
        graph = TaskGraph(
            goal="自依赖测试",
            tasks=[TaskNode(id="t1", description="自依赖", assigned_agent="research", dependencies=["t1"])],
        )
        problems = graph.validate()
        assert any("Cycle" in p for p in problems)

    def test_parallel_root_tasks_valid(self, parallel_dag):
        """正向：多个根任务并行应通过验证。"""
        assert parallel_dag.is_valid() is True


# ============================================================
# TaskGraph 查询方法测试
# ============================================================

class TestTaskGraphQueries:
    """TaskGraph 查询方法测试。"""

    def test_get_task_found(self, simple_dag):
        """正向：通过 ID 查找任务。"""
        task = simple_dag.get_task("t1")
        assert task is not None
        assert task.id == "t1"

    def test_get_task_not_found(self, simple_dag):
        """负向：查找不存在的任务返回 None。"""
        task = simple_dag.get_task("nonexistent")
        assert task is None

    def test_get_roots(self, parallel_dag):
        """正向：获取根任务（无依赖的任务）。"""
        roots = parallel_dag.get_roots()
        assert len(roots) == 2
        root_ids = {r.id for r in roots}
        assert root_ids == {"t1", "t2"}

    def test_get_leaves(self, parallel_dag):
        """正向：获取叶子任务（不被其他任务依赖的任务）。"""
        leaves = parallel_dag.get_leaves()
        assert len(leaves) == 1
        assert leaves[0].id == "t3"

    def test_get_dependents(self, simple_dag):
        """正向：获取依赖于指定任务的下游任务。"""
        dependents = simple_dag.get_dependents("t1")
        assert len(dependents) == 1
        assert dependents[0].id == "t2"

    def test_get_dependents_no_downstream(self, simple_dag):
        """边界：无下游依赖时返回空列表。"""
        dependents = simple_dag.get_dependents("t3")
        assert dependents == []


# ============================================================
# TaskGraph 环路检测（DFS 三色标记法）测试
# ============================================================

class TestCycleDetection:
    """DFS 三色标记法环路检测测试。

    契约（S003）：使用 DFS 三色标记法检测环路。
    - WHITE(0): 未访问
    - GRAY(1): 访问中（在当前 DFS 栈中）
    - BLACK(2): 已完成
    遇到 GRAY 节点 = 检测到后向边 = 存在环路
    """

    def test_simple_cycle(self):
        """负向：简单环路 A -> B -> A。"""
        graph = TaskGraph(
            goal="简单环路",
            tasks=[
                TaskNode(id="a", description="A", assigned_agent="research", dependencies=["b"]),
                TaskNode(id="b", description="B", assigned_agent="data", dependencies=["a"]),
            ],
        )
        assert graph._has_cycle() is True

    def test_three_node_cycle(self, cyclic_dag):
        """负向：三节点环路 t1 -> t2 -> t3 -> t1。"""
        assert cyclic_dag._has_cycle() is True

    def test_no_cycle_in_linear_dag(self, simple_dag):
        """正向：线性 DAG 无环路。"""
        assert simple_dag._has_cycle() is False

    def test_no_cycle_in_parallel_dag(self, parallel_dag):
        """正向：并行 DAG 无环路。"""
        assert parallel_dag._has_cycle() is False

    def test_self_loop_is_cycle(self):
        """负向：自环（任务依赖自身）是环路。"""
        graph = TaskGraph(
            goal="自环",
            tasks=[TaskNode(id="a", description="A", assigned_agent="research", dependencies=["a"])],
        )
        assert graph._has_cycle() is True

    def test_disconnected_graph_no_cycle(self):
        """正向：不连通图（多个独立子图）无环路。"""
        graph = TaskGraph(
            goal="不连通图",
            tasks=[
                TaskNode(id="a", description="A", assigned_agent="research", dependencies=[]),
                TaskNode(id="b", description="B", assigned_agent="data", dependencies=[]),
            ],
        )
        assert graph._has_cycle() is False


# ============================================================
# TaskGraph 深度计算测试
# ============================================================

class TestDepthComputation:
    """DAG 深度计算测试。

    契约（S003）：深度 = 从根到叶的最长路径长度。
    """

    def test_linear_depth(self, simple_dag):
        """正向：线性 DAG 深度 = 节点数 - 1。"""
        depth = simple_dag._compute_depth()
        assert depth == 2  # t1(0) -> t2(1) -> t3(2)

    def test_parallel_depth(self, parallel_dag):
        """正向：并行 DAG 深度 = 最长路径。"""
        depth = parallel_dag._compute_depth()
        assert depth == 1  # t1,t2(0) -> t3(1)

    def test_empty_graph_depth(self):
        """边界：空图深度为 0。"""
        graph = TaskGraph(goal="空", tasks=[])
        assert graph._compute_depth() == 0

    def test_single_node_depth(self):
        """边界：单节点深度为 0。"""
        graph = TaskGraph(
            goal="单节点",
            tasks=[TaskNode(id="a", description="A", assigned_agent="research")],
        )
        assert graph._compute_depth() == 0


# ============================================================
# TaskGraphEngine 拓扑分层测试（Kahn 算法）
# ============================================================

class TestTopologicalLevels:
    """Kahn 算法拓扑分层测试。

    契约（S003）：
    - 入度为 0 的节点构成第一层
    - 移除当前层节点后，新的入度 0 节点构成下一层
    - 同层任务可并行执行
    """

    def test_linear_dag_levels(self, simple_dag, graph_engine):
        """正向：线性 DAG 分为 3 层。"""
        levels = graph_engine.topological_levels(simple_dag)
        assert len(levels) == 3
        assert [t.id for t in levels[0]] == ["t1"]
        assert [t.id for t in levels[1]] == ["t2"]
        assert [t.id for t in levels[2]] == ["t3"]

    def test_parallel_dag_levels(self, parallel_dag, graph_engine):
        """正向：并行 DAG 分为 2 层，第一层含 2 个并行任务。"""
        levels = graph_engine.topological_levels(parallel_dag)
        assert len(levels) == 2
        level0_ids = {t.id for t in levels[0]}
        assert level0_ids == {"t1", "t2"}
        assert [t.id for t in levels[1]] == ["t3"]

    def test_single_node_levels(self, graph_engine):
        """边界：单节点图只有 1 层。"""
        graph = TaskGraph(
            goal="单节点",
            tasks=[TaskNode(id="a", description="A", assigned_agent="research")],
        )
        levels = graph_engine.topological_levels(graph)
        assert len(levels) == 1
        assert levels[0][0].id == "a"

    def test_empty_graph_levels(self, graph_engine):
        """边界：空图没有层级。"""
        graph = TaskGraph(goal="空", tasks=[])
        levels = graph_engine.topological_levels(graph)
        assert len(levels) == 0

    def test_diamond_dag_levels(self, graph_engine):
        """正向：菱形 DAG（A -> B, A -> C, B -> D, C -> D）分为 3 层。"""
        graph = TaskGraph(
            goal="菱形",
            tasks=[
                TaskNode(id="a", description="A", assigned_agent="research", dependencies=[]),
                TaskNode(id="b", description="B", assigned_agent="data", dependencies=["a"]),
                TaskNode(id="c", description="C", assigned_agent="research", dependencies=["a"]),
                TaskNode(id="d", description="D", assigned_agent="data", dependencies=["b", "c"]),
            ],
        )
        levels = graph_engine.topological_levels(graph)
        assert len(levels) == 3
        assert [t.id for t in levels[0]] == ["a"]
        level1_ids = {t.id for t in levels[1]}
        assert level1_ids == {"b", "c"}
        assert [t.id for t in levels[2]] == ["d"]


# ============================================================
# TaskGraphEngine 执行测试
# ============================================================

class TestTaskGraphExecution:
    """TaskGraphEngine.execute() 执行测试。

    契约（S003）：
    - 同层任务 asyncio.gather 并行执行
    - 上游结果注入下游 input_context
    - 单任务超时和重试机制
    - 无效图直接返回 FAILED
    """

    @pytest.mark.asyncio
    async def test_execute_simple_dag(self, simple_dag, graph_engine, mock_specialist):
        """正向：简单线性 DAG 执行成功。"""
        specialists = {"research": mock_specialist, "data": mock_specialist}
        results = await graph_engine.execute(simple_dag, specialists)

        assert len(results) == 3
        for tid in ["t1", "t2", "t3"]:
            assert tid in results
            assert results[tid].is_success

    @pytest.mark.asyncio
    async def test_execute_parallel_dag(self, parallel_dag, graph_engine, mock_specialist):
        """正向：并行 DAG 执行成功，t1 和 t2 应并行执行。"""
        specialists = {"research": mock_specialist, "data": mock_specialist}
        results = await graph_engine.execute(parallel_dag, specialists)

        assert len(results) == 3
        for tid in ["t1", "t2", "t3"]:
            assert results[tid].is_success

    @pytest.mark.asyncio
    async def test_execute_invalid_graph(self, cyclic_dag, graph_engine, mock_specialist):
        """负向：无效图（含环路）执行时所有任务标记为 FAILED。"""
        specialists = {"research": mock_specialist, "data": mock_specialist}
        results = await graph_engine.execute(cyclic_dag, specialists)

        for result in results.values():
            assert result.is_failed

    @pytest.mark.asyncio
    async def test_execute_missing_specialist(self, graph_engine):
        """负向：缺少对应 Specialist 时任务标记为 FAILED。"""
        graph = TaskGraph(
            goal="缺少专家",
            tasks=[TaskNode(id="t1", description="任务1", assigned_agent="nonexistent_agent")],
        )
        specialists = {"research": AsyncMock()}

        results = await graph_engine.execute(graph, specialists)
        assert results["t1"].is_failed
        assert "No specialist" in results["t1"].error

    @pytest.mark.asyncio
    async def test_context_injection(self, graph_engine, mock_specialist):
        """正向：上游结果注入下游 input_context。"""
        executed_tasks = []

        async def _execute(task, shared_context):
            executed_tasks.append(task)
            return TaskResult(
                task_id=task.id,
                status=TaskStatus.COMPLETED,
                output=f"output_{task.id}",
                duration_ms=100.0,
            )

        mock_specialist.execute = _execute

        graph = TaskGraph(
            goal="上下文注入测试",
            tasks=[
                TaskNode(id="t1", description="上游任务", assigned_agent="research", dependencies=[]),
                TaskNode(id="t2", description="下游任务", assigned_agent="research", dependencies=["t1"]),
            ],
        )
        specialists = {"research": mock_specialist}
        await graph_engine.execute(graph, specialists)

        # 下游任务 t2 的 input_context 应包含上游 t1 的输出
        t2_task = next(t for t in executed_tasks if t.id == "t2")
        assert "output_t1" in t2_task.input_context

    @pytest.mark.asyncio
    async def test_task_timeout(self, graph_engine, mock_timeout_specialist):
        """正向：任务超时后标记为 FAILED。"""
        graph = TaskGraph(
            goal="超时测试",
            tasks=[
                TaskNode(
                    id="t1",
                    description="超时任务",
                    assigned_agent="research",
                    timeout_seconds=1,  # 1秒超时
                    max_retries=0,  # 不重试
                ),
            ],
        )
        specialists = {"research": mock_timeout_specialist}
        results = await graph_engine.execute(graph, specialists)

        assert results["t1"].is_failed
        assert "timed out" in results["t1"].error.lower() or "timeout" in results["t1"].error.lower()

    @pytest.mark.asyncio
    async def test_task_retry_on_failure(self, graph_engine, mock_failing_specialist):
        """正向：任务失败后重试。"""
        attempt_count = 0

        async def _execute(task, shared_context):
            nonlocal attempt_count
            attempt_count += 1
            if attempt_count < 3:
                raise RuntimeError("temporary failure")
            return TaskResult(
                task_id=task.id,
                status=TaskStatus.COMPLETED,
                output="success after retries",
                duration_ms=100.0,
            )

        mock_failing_specialist.execute = _execute

        graph = TaskGraph(
            goal="重试测试",
            tasks=[
                TaskNode(
                    id="t1",
                    description="重试任务",
                    assigned_agent="research",
                    max_retries=3,
                    timeout_seconds=10,
                ),
            ],
        )
        specialists = {"research": mock_failing_specialist}
        results = await graph_engine.execute(graph, specialists)

        assert results["t1"].is_success
        assert attempt_count >= 3  # 至少尝试了3次


# ============================================================
# TaskResult 测试
# ============================================================

class TestTaskResult:
    """TaskResult 状态判断测试。"""

    def test_completed_is_success(self):
        """正向：COMPLETED 状态的 is_success 返回 True。"""
        result = TaskResult(task_id="t1", status=TaskStatus.COMPLETED, output="done")
        assert result.is_success is True
        assert result.is_failed is False

    def test_failed_is_failed(self):
        """正向：FAILED 状态的 is_failed 返回 True。"""
        result = TaskResult(task_id="t1", status=TaskStatus.FAILED, error="error")
        assert result.is_failed is True
        assert result.is_success is False

    def test_pending_is_neither(self):
        """正向：PENDING 状态既不是成功也不是失败。"""
        result = TaskResult(task_id="t1", status=TaskStatus.PENDING)
        assert result.is_success is False
        assert result.is_failed is False


# ============================================================
# TaskNode 测试
# ============================================================

class TestTaskNode:
    """TaskNode 数据结构测试。"""

    def test_default_values(self):
        """正向：默认值正确。"""
        node = TaskNode(id="t1", description="测试", assigned_agent="research")
        assert node.dependencies == []
        assert node.priority == 1
        assert node.expected_output == ""
        assert node.input_context == ""
        assert node.max_retries == 2
        assert node.timeout_seconds == 60
        assert node.metadata == {}

    def test_custom_values(self):
        """正向：自定义值正确。"""
        node = TaskNode(
            id="t1",
            description="测试",
            assigned_agent="research",
            dependencies=["t0"],
            priority=3,
            expected_output="JSON格式",
            max_retries=5,
            timeout_seconds=120,
            metadata={"key": "value"},
        )
        assert node.dependencies == ["t0"]
        assert node.priority == 3
        assert node.max_retries == 5
        assert node.timeout_seconds == 120

    def test_hash_based_on_id(self):
        """正向：TaskNode 的哈希值基于 id。"""
        node1 = TaskNode(id="t1", description="A", assigned_agent="research")
        node2 = TaskNode(id="t1", description="B", assigned_agent="data")
        assert hash(node1) == hash(node2)

    def test_different_ids_different_hash(self):
        """正向：不同 id 的 TaskNode 哈希值不同。"""
        node1 = TaskNode(id="t1", description="A", assigned_agent="research")
        node2 = TaskNode(id="t2", description="A", assigned_agent="research")
        assert hash(node1) != hash(node2)
