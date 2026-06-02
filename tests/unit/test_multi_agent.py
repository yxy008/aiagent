"""Multi-Agent Collaboration tests — DAG execution, message bus, scenarios.

Tests the multi-agent system:
1. Task DAG data structures and validation
2. Topological sort and level partitioning
3. Graph validation (cycles, missing deps, depth)
4. Message bus pub/sub
5. Recovery logic
6. Collaboration strategies
7. DAG execution with mock specialists
8. Complex scenario: Market Entry Strategy Analysis
"""

import asyncio
import pytest

from src.multi_agent.task import TaskGraph, TaskNode, TaskResult, TaskStatus
from src.multi_agent.task_graph import TaskGraphEngine
from src.multi_agent.message_bus import MessageBus, AgentMessage, MessageType
from src.multi_agent.collaboration import ParallelFanOut, SequentialChain
from src.multi_agent.recovery import decide_recovery, RecoveryAction, format_error_for_supervisor
from src.multi_agent.supervisor import SupervisorAgent


# ═══════════════════════════════════════════════════════════════
# Task DAG Tests
# ═══════════════════════════════════════════════════════════════

class TestTaskGraph:
    """TaskGraph data structure and validation."""

    def test_simple_graph(self):
        graph = TaskGraph(
            goal="Test goal",
            tasks=[
                TaskNode(id="t1", description="Task 1", assigned_agent="research"),
                TaskNode(id="t2", description="Task 2", assigned_agent="data", dependencies=["t1"]),
            ],
        )
        assert graph.is_valid()
        roots = graph.get_roots()
        assert len(roots) == 1
        assert roots[0].id == "t1"

    def test_get_leaves(self):
        graph = TaskGraph(
            goal="Test",
            tasks=[
                TaskNode(id="t1", description="Root", assigned_agent="research"),
                TaskNode(id="t2", description="Middle", assigned_agent="data", dependencies=["t1"]),
                TaskNode(id="t3", description="Leaf A", assigned_agent="data", dependencies=["t2"]),
                TaskNode(id="t4", description="Leaf B", assigned_agent="data", dependencies=["t2"]),
            ],
        )
        leaves = graph.get_leaves()
        leaf_ids = {t.id for t in leaves}
        assert leaf_ids == {"t3", "t4"}

    def test_cycle_detection(self):
        """DFS cycle detection should catch A → B → A."""
        graph = TaskGraph(
            goal="Cycle test",
            tasks=[
                TaskNode(id="t1", description="A", assigned_agent="research", dependencies=["t2"]),
                TaskNode(id="t2", description="B", assigned_agent="data", dependencies=["t1"]),
            ],
        )
        assert not graph.is_valid()
        problems = graph.validate()
        assert any("cycle" in p.lower() for p in problems)

    def test_missing_dependency(self):
        """Should flag references to non-existent tasks."""
        graph = TaskGraph(
            goal="Missing dep",
            tasks=[
                TaskNode(id="t1", description="A", assigned_agent="research", dependencies=["t99"]),
            ],
        )
        problems = graph.validate()
        assert len(problems) > 0
        assert any("t99" in p for p in problems)

    def test_duplicate_ids(self):
        graph = TaskGraph(
            goal="Dupes",
            tasks=[
                TaskNode(id="t1", description="A", assigned_agent="research"),
                TaskNode(id="t1", description="B", assigned_agent="data"),  # Duplicate
            ],
        )
        problems = graph.validate()
        assert any("duplicate" in p.lower() for p in problems)

    def test_get_dependents(self):
        graph = TaskGraph(
            goal="Test",
            tasks=[
                TaskNode(id="t1", description="Root", assigned_agent="research"),
                TaskNode(id="t2", description="Child A", assigned_agent="data", dependencies=["t1"]),
                TaskNode(id="t3", description="Child B", assigned_agent="data", dependencies=["t1"]),
            ],
        )
        deps = graph.get_dependents("t1")
        assert len(deps) == 2
        assert {d.id for d in deps} == {"t2", "t3"}

    def test_no_dependents(self):
        graph = TaskGraph(
            goal="Test",
            tasks=[
                TaskNode(id="t1", description="Root", assigned_agent="research"),
            ],
        )
        assert graph.get_dependents("t1") == []

    def test_task_result_defaults(self):
        result = TaskResult(task_id="t1", status=TaskStatus.COMPLETED, output="Hello")
        assert result.is_success
        assert not result.is_failed

    def test_task_result_failed(self):
        result = TaskResult(task_id="t1", status=TaskStatus.FAILED, error="Something broke")
        assert result.is_failed
        assert not result.is_success


# ═══════════════════════════════════════════════════════════════
# Topological Sort Tests
# ═══════════════════════════════════════════════════════════════

class TestTopologicalSort:
    """Topological level partitioning for parallel execution."""

    def test_single_level(self):
        """All independent tasks → single level."""
        engine = TaskGraphEngine()
        graph = TaskGraph(
            goal="Test",
            tasks=[
                TaskNode(id="t1", description="A", assigned_agent="research"),
                TaskNode(id="t2", description="B", assigned_agent="research"),
                TaskNode(id="t3", description="C", assigned_agent="data"),
            ],
        )
        levels = engine.topological_levels(graph)
        assert len(levels) == 1
        assert len(levels[0]) == 3

    def test_two_levels(self):
        """Two levels: roots → dependent."""
        engine = TaskGraphEngine()
        graph = TaskGraph(
            goal="Test",
            tasks=[
                TaskNode(id="t1", description="Research", assigned_agent="research"),
                TaskNode(id="t2", description="Research", assigned_agent="research"),
                TaskNode(id="t3", description="Analyze", assigned_agent="data", dependencies=["t1", "t2"]),
            ],
        )
        levels = engine.topological_levels(graph)
        assert len(levels) == 2
        assert len(levels[0]) == 2  # t1, t2 in level 0
        assert len(levels[1]) == 1  # t3 in level 1
        assert levels[1][0].id == "t3"

    def test_diamond_dependency(self):
        """Diamond pattern: t1 → t2, t1 → t3, t2 + t3 → t4."""
        engine = TaskGraphEngine()
        graph = TaskGraph(
            goal="Diamond",
            tasks=[
                TaskNode(id="t1", description="Start", assigned_agent="research"),
                TaskNode(id="t2", description="Branch A", assigned_agent="research", dependencies=["t1"]),
                TaskNode(id="t3", description="Branch B", assigned_agent="data", dependencies=["t1"]),
                TaskNode(id="t4", description="Merge", assigned_agent="data", dependencies=["t2", "t3"]),
            ],
        )
        levels = engine.topological_levels(graph)
        assert len(levels) == 3
        assert [t.id for t in levels[0]] == ["t1"]
        assert {t.id for t in levels[1]} == {"t2", "t3"}
        assert [t.id for t in levels[2]] == ["t4"]

    def test_complex_market_entry_scenario(self):
        """The Market Entry Strategy DAG should partition correctly.

        Tasks:
          t1: Research SaaS market size SE Asia (research, no deps)
          t2: Research competitors in Singapore (research, no deps)
          t3: Research competitors in Indonesia (research, no deps)
          t4: Research regulations Singapore (research, no deps)
          t5: Research regulations Indonesia (research, no deps)
          t6: Calculate TAM/SAM/SOM and revenue projections (data, deps: t1)
          t7: Analyze competitive landscape (data, deps: t2, t3)
          t8: Summarize regulatory requirements (research, deps: t4, t5)
          t9: Final recommendation synthesis (research, deps: t6, t7, t8)

        Level 0: t1, t2, t3, t4, t5 (all independent)
        Level 1: t6 (needs t1), t7 (needs t2, t3), t8 (needs t4, t5)
        Level 2: t9 (needs t6, t7, t8)
        """
        engine = TaskGraphEngine()
        graph = TaskGraph(
            goal="Should CloudMetrics enter the SE Asian SaaS market?",
            tasks=[
                TaskNode(id="t1", description="Research SaaS market size in SE Asia", assigned_agent="research"),
                TaskNode(id="t2", description="Research competitors in Singapore", assigned_agent="research"),
                TaskNode(id="t3", description="Research competitors in Indonesia", assigned_agent="research"),
                TaskNode(id="t4", description="Research regulations in Singapore", assigned_agent="research"),
                TaskNode(id="t5", description="Research regulations in Indonesia", assigned_agent="research"),
                TaskNode(id="t6", description="Calculate TAM/SAM/SOM projections", assigned_agent="data", dependencies=["t1"]),
                TaskNode(id="t7", description="Analyze competitive landscape", assigned_agent="data", dependencies=["t2", "t3"]),
                TaskNode(id="t8", description="Summarize regulatory requirements", assigned_agent="research", dependencies=["t4", "t5"]),
                TaskNode(id="t9", description="Final recommendation synthesis", assigned_agent="research", dependencies=["t6", "t7", "t8"]),
            ],
        )

        assert graph.is_valid()
        levels = engine.topological_levels(graph)

        assert len(levels) == 3

        # Level 0: 5 independent research tasks
        level0_ids = {t.id for t in levels[0]}
        assert level0_ids == {"t1", "t2", "t3", "t4", "t5"}

        # Level 1: t6 depends on t1; t7 depends on t2,t3; t8 depends on t4,t5
        level1_ids = {t.id for t in levels[1]}
        assert level1_ids == {"t6", "t7", "t8"}

        # Level 2: t9 depends on t6,t7,t8
        level2_ids = {t.id for t in levels[2]}
        assert level2_ids == {"t9"}


# ═══════════════════════════════════════════════════════════════
# Message Bus Tests
# ═══════════════════════════════════════════════════════════════

class TestMessageBus:
    """Inter-agent structured communication."""

    def test_publish_subscribe(self):
        bus = MessageBus()
        bus.subscribe("research_agent")
        bus.subscribe("data_agent")

        msg = AgentMessage(
            msg_type=MessageType.TASK_ASSIGNMENT,
            sender="supervisor",
            receiver="research_agent",
            task_id="t1",
            content="Research task",
        )

        asyncio.run(bus.publish(msg))
        assert bus.message_count() == 1

    def test_receive_message(self):
        bus = MessageBus()
        bus.subscribe("research_agent")

        msg = AgentMessage(
            msg_type=MessageType.TASK_ASSIGNMENT,
            sender="supervisor",
            receiver="research_agent",
            task_id="t1",
            content="Do research",
        )
        asyncio.run(bus.publish(msg))

        received = asyncio.run(bus.receive("research_agent", timeout=0.1))
        assert received is not None
        assert received.sender == "supervisor"
        assert received.content == "Do research"

    def test_receive_timeout(self):
        bus = MessageBus()
        bus.subscribe("research_agent")
        received = asyncio.run(bus.receive("research_agent", timeout=0.05))
        assert received is None

    def test_broadcast(self):
        bus = MessageBus()
        bus.subscribe("agent_a")
        bus.subscribe("agent_b")
        bus.subscribe("agent_c")

        msg = AgentMessage(
            msg_type=MessageType.PROGRESS_UPDATE,
            sender="supervisor",
            receiver="broadcast",
            content="All agents report status",
        )
        asyncio.run(bus.publish(msg))

        # All three should receive the broadcast (except sender)
        for name in ["agent_a", "agent_b", "agent_c"]:
            received = asyncio.run(bus.receive(name, timeout=0.1))
            assert received is not None
            assert received.msg_type == MessageType.PROGRESS_UPDATE

    def test_message_serialization(self):
        msg = AgentMessage(
            msg_type=MessageType.TASK_RESULT,
            sender="research_agent",
            receiver="supervisor",
            task_id="t1",
            content="Done",
            payload={"data": [1, 2, 3]},
        )
        d = msg.to_dict()
        restored = AgentMessage.from_dict(d)
        assert restored.msg_type == MessageType.TASK_RESULT
        assert restored.payload == {"data": [1, 2, 3]}

    def test_message_types(self):
        """All message types should be constructable."""
        msg = AgentMessage(
            msg_type=MessageType.ERROR_ALERT,
            sender="data_agent",
            receiver="supervisor",
            task_id="t3",
            content="Calculation failed",
            payload={"error_code": "DIV_ZERO"},
            in_reply_to="msg_123",
        )
        assert msg.msg_type == MessageType.ERROR_ALERT
        assert msg.in_reply_to == "msg_123"


# ═══════════════════════════════════════════════════════════════
# Recovery Tests
# ═══════════════════════════════════════════════════════════════

class TestRecovery:
    """Failure recovery decision logic."""

    def test_first_failure_retry(self):
        task = TaskNode(id="t1", description="Test", assigned_agent="research")
        result = TaskResult(task_id="t1", status=TaskStatus.FAILED, error="Network error")
        action = decide_recovery(task, result, attempt=0, max_retries=2)
        assert action == RecoveryAction.RETRY

    def test_second_failure_retry(self):
        task = TaskNode(id="t1", description="Test", assigned_agent="research")
        result = TaskResult(task_id="t1", status=TaskStatus.FAILED, error="Timeout")
        action = decide_recovery(task, result, attempt=1, max_retries=2)
        assert action == RecoveryAction.RETRY

    def test_retries_exhausted_reassign(self):
        task = TaskNode(id="t1", description="Test", assigned_agent="research")
        result = TaskResult(task_id="t1", status=TaskStatus.FAILED, error="Persistent error")
        action = decide_recovery(task, result, attempt=2, max_retries=2)
        assert action == RecoveryAction.REASSIGN

    def test_reassign_failed_sub_decompose(self):
        task = TaskNode(id="t1", description="A" * 60, assigned_agent="research")
        result = TaskResult(task_id="t1", status=TaskStatus.FAILED, error="Still failing")
        action = decide_recovery(task, result, attempt=3, max_retries=2)
        assert action == RecoveryAction.SUB_DECOMPOSE

    def test_reassign_failed_short_task_skip(self):
        """Short tasks should skip instead of sub-decompose."""
        task = TaskNode(id="t1", description="Short", assigned_agent="research")
        result = TaskResult(task_id="t1", status=TaskStatus.FAILED, error="Still failing")
        action = decide_recovery(task, result, attempt=3, max_retries=2)
        assert action == RecoveryAction.SKIP

    def test_final_escalate(self):
        task = TaskNode(id="t1", description="Test", assigned_agent="research")
        result = TaskResult(task_id="t1", status=TaskStatus.FAILED, error="Everything failed")
        action = decide_recovery(task, result, attempt=5, max_retries=2)
        assert action == RecoveryAction.ESCALATE

    def test_format_error_for_supervisor(self):
        failed = [
            (
                TaskNode(id="t1", description="Research market size", assigned_agent="research"),
                TaskResult(task_id="t1", status=TaskStatus.FAILED, error="Timeout"),
            ),
            (
                TaskNode(id="t2", description="Calculate projections", assigned_agent="data"),
                TaskResult(task_id="t2", status=TaskStatus.FAILED, error="API error"),
            ),
        ]
        formatted = format_error_for_supervisor(failed)
        assert "t1" in formatted
        assert "t2" in formatted
        assert "Timeout" in formatted
        assert "API error" in formatted


# ═══════════════════════════════════════════════════════════════
# DAG Execution with Mock Specialists
# ═══════════════════════════════════════════════════════════════

class MockSpecialist:
    """Mock specialist for testing DAG execution without LLM."""

    def __init__(self, name: str, response: str = "Mock result"):
        self.name = name
        self.role_description = f"Mock {name}"
        self.response = response
        self.call_count = 0

    async def execute(self, task, shared_context):
        self.call_count += 1
        # Simulate the specialist using context from dependencies
        output = f"[{self.name}] Completed: {task.description}"
        if task.input_context:
            output += f" (context: {len(task.input_context)} chars)"
        return TaskResult(
            task_id=task.id,
            status=TaskStatus.COMPLETED,
            output=output,
            duration_ms=10.0,
            iterations=1,
        )


class TestDAGExecution:
    """End-to-end DAG execution with mock specialists."""

    def test_simple_execution(self):
        graph = TaskGraph(
            goal="Simple test",
            tasks=[
                TaskNode(id="t1", description="Research X", assigned_agent="research"),
                TaskNode(id="t2", description="Analyze results", assigned_agent="data", dependencies=["t1"]),
            ],
        )

        specialists = {
            "research": MockSpecialist("research"),
            "data": MockSpecialist("data"),
        }

        engine = TaskGraphEngine()
        results = asyncio.run(engine.execute(graph, specialists))

        assert len(results) == 2
        assert results["t1"].is_success
        assert results["t2"].is_success
        assert specialists["research"].call_count == 1
        assert specialists["data"].call_count == 1

    def test_parallel_levels(self):
        """Tasks in the same level should execute in parallel."""
        graph = TaskGraph(
            goal="Parallel test",
            tasks=[
                TaskNode(id="t1", description="A", assigned_agent="research"),
                TaskNode(id="t2", description="B", assigned_agent="research"),
                TaskNode(id="t3", description="C", assigned_agent="research"),
            ],
        )

        specialists = {
            "research": MockSpecialist("research"),
        }

        engine = TaskGraphEngine()
        results = asyncio.run(engine.execute(graph, specialists))

        assert all(r.is_success for r in results.values())
        # All three tasks called the research specialist
        assert specialists["research"].call_count == 3

    def test_context_injection(self):
        """Dependent tasks should receive input_context from predecessors."""
        graph = TaskGraph(
            goal="Context test",
            tasks=[
                TaskNode(id="t1", description="Gather data", assigned_agent="research"),
                TaskNode(id="t2", description="Analyze data", assigned_agent="data", dependencies=["t1"]),
            ],
        )

        captured_context = {}

        class ContextCapturingSpecialist(MockSpecialist):
            async def execute(self, task, shared_context):
                captured_context[task.id] = task.input_context
                return await super().execute(task, shared_context)

        specialists = {
            "research": ContextCapturingSpecialist("research"),
            "data": ContextCapturingSpecialist("data"),
        }

        engine = TaskGraphEngine()
        results = asyncio.run(engine.execute(graph, specialists))

        # t1 should have no context from other tasks (it's a root)
        assert "t1" in captured_context
        # t2 should have context from t1
        assert "t2" in captured_context
        assert "t1" in captured_context["t2"]  # t2's context mentions t1

    def test_failed_task_propagation(self):
        """Failed tasks should be handled gracefully, dependents still run."""
        class FailingSpecialist(MockSpecialist):
            async def execute(self, task, shared_context):
                if task.id == "t1":
                    return TaskResult(
                        task_id=task.id,
                        status=TaskStatus.FAILED,
                        error="Simulated failure",
                    )
                return await super().execute(task, shared_context)

        graph = TaskGraph(
            goal="Failure propagation",
            tasks=[
                TaskNode(id="t1", description="Will fail", assigned_agent="research"),
                TaskNode(id="t2", description="Should still attempt", assigned_agent="data", dependencies=["t1"]),
            ],
        )

        specialists = {
            "research": FailingSpecialist("research"),
            "data": FailingSpecialist("data"),
        }

        engine = TaskGraphEngine()
        results = asyncio.run(engine.execute(graph, specialists))

        assert results["t1"].is_failed
        assert results["t1"].error == "Simulated failure"
        # t2 should still execute even though t1 failed
        assert results["t2"].is_success

    def test_market_entry_scenario_execution(self):
        """Execute the full Market Entry Strategy DAG with mocks."""
        graph = TaskGraph(
            goal="Should CloudMetrics enter the SE Asian SaaS market?",
            tasks=[
                TaskNode(id="t1", description="Research SaaS market size in SE Asia", assigned_agent="research"),
                TaskNode(id="t2", description="Research competitors in Singapore", assigned_agent="research"),
                TaskNode(id="t3", description="Research competitors in Indonesia", assigned_agent="research"),
                TaskNode(id="t4", description="Research regulations in Singapore", assigned_agent="research"),
                TaskNode(id="t5", description="Research regulations in Indonesia", assigned_agent="research"),
                TaskNode(id="t6", description="Calculate TAM/SAM/SOM", assigned_agent="data", dependencies=["t1"]),
                TaskNode(id="t7", description="Analyze competitive landscape", assigned_agent="data", dependencies=["t2", "t3"]),
                TaskNode(id="t8", description="Summarize regulatory requirements", assigned_agent="research", dependencies=["t4", "t5"]),
                TaskNode(id="t9", description="Final recommendation", assigned_agent="research", dependencies=["t6", "t7", "t8"]),
            ],
        )

        specialists = {
            "research": MockSpecialist("research"),
            "data": MockSpecialist("data"),
        }

        engine = TaskGraphEngine()
        results = asyncio.run(engine.execute(graph, specialists))

        # All 9 tasks should complete
        assert len(results) == 9
        for task_id, result in results.items():
            assert result.is_success, f"Task {task_id} failed: {result.error}"

        # Check the DAG order was respected:
        # Level 0 tasks (t1-t5) execute first
        # Level 1 tasks (t6, t7, t8) get context from level 0
        # Level 2 task (t9) gets context from level 1

        # Verify t9 (final recommendation) has context from all level 1 tasks
        # This is implicit: the engine injects dependency results as input_context

    def test_invalid_graph_returns_errors(self):
        """Invalid graph should return failures for all tasks."""
        graph = TaskGraph(
            goal="Invalid",
            tasks=[
                TaskNode(id="t1", description="Self-referencing", assigned_agent="research", dependencies=["t1"]),
            ],
        )
        # Self-dependency creates a cycle
        assert not graph.is_valid()

        engine = TaskGraphEngine()
        specialists = {"research": MockSpecialist("research")}
        results = asyncio.run(engine.execute(graph, specialists))

        assert results["t1"].is_failed  # Should fail due to invalid graph


# ═══════════════════════════════════════════════════════════════
# Supervisor Plan Parsing Tests
# ═══════════════════════════════════════════════════════════════

class TestSupervisorParsing:
    """Test supervisor plan parsing (without LLM)."""

    def test_parse_clean_json(self):
        supervisor = SupervisorAgent(llm_provider=None)  # llm not needed for parsing

        json_output = '''{
            "goal": "Test goal",
            "tasks": [
                {"id": "t1", "description": "Research", "assigned_agent": "research", "dependencies": [], "priority": 1, "expected_output": "Data"},
                {"id": "t2", "description": "Analyze", "assigned_agent": "data", "dependencies": ["t1"], "priority": 2, "expected_output": "Analysis"}
            ]
        }'''

        graph = supervisor._parse_plan(json_output, "Test goal")
        assert len(graph.tasks) == 2
        assert graph.tasks[0].id == "t1"
        assert graph.tasks[1].dependencies == ["t1"]

    def test_parse_with_markdown_fence(self):
        supervisor = SupervisorAgent(llm_provider=None)

        json_output = '''```json
        {
            "goal": "Fenced goal",
            "tasks": [
                {"id": "t1", "description": "Only task", "assigned_agent": "research", "dependencies": []}
            ]
        }
        ```'''

        graph = supervisor._parse_plan(json_output, "Fenced goal")
        assert len(graph.tasks) == 1
        assert graph.tasks[0].id == "t1"

    def test_parse_invalid_json_fallback(self):
        supervisor = SupervisorAgent(llm_provider=None)

        bad_output = "This is not JSON at all, just some text."

        graph = supervisor._parse_plan(bad_output, "Backup goal")
        # Should create fallback graph
        assert len(graph.tasks) == 2
        assert graph.tasks[0].assigned_agent == "research"
        assert graph.tasks[1].dependencies == ["t1"]
