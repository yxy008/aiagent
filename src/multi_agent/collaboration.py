"""多 Agent 协作策略 —— CollaborationStrategy 抽象基类及具体实现。
该文件在多智能体架构中的角色：
  定义同一层级内多个任务的不同执行策略。不同的策略适用于
  不同的场景需求（并行加速、严格有序、多方辩论等）。

具体策略实现：
- ParallelFanOut: 同层所有任务并发执行（默认策略）
- SequentialChain: 任务逐个串行执行，前一个输出传递给后一个
- DebateConsensus: 两个专家独立执行同一任务，多方比较结果
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from src.multi_agent.task import TaskGraph, TaskNode, TaskResult


class CollaborationStrategy(ABC):
    """多 Agent 协作策略的抽象基类。

    定义统一的 execute 接口，子类实现不同的协作模式。
    所有策略接收同一层级内的任务列表和可用的 Specialist 映射，
    返回对应的 TaskResult 列表。
    """

    @abstractmethod
    async def execute(
        self,
        tasks: list[TaskNode],  # 当前层级要执行的任务列表
        specialists: dict[str, Any],  # Agent 名称 → SpecialistAgent 实例的映射
        shared_context: dict[str, Any],  # 跨任务共享上下文
    ) -> list[TaskResult]:
        """执行策略的抽象方法，子类必须实现。

        参数：
            tasks:          要执行的任务节点列表
            specialists:    可用的专家 Agent 映射
            shared_context: 全局共享上下文

        返回：
            每个任务对应的 TaskResult 列表
        """
        ...


class ParallelFanOut(CollaborationStrategy):
    """并行扇出策略 —— 同层所有任务通过 asyncio.gather 并发执行。

    这是默认的协作策略。同一拓扑层级中的任务按照定义是相互独立的
    （没有依赖关系），因此可以安全地并行运行，大幅提升执行效率。

    适用场景：大规模并行研究、独立计算等
    """

    async def execute(
        self,
        tasks: list[TaskNode],
        specialists: dict[str, Any],
        shared_context: dict[str, Any],
    ) -> list[TaskResult]:
        import asyncio

        # 定义单个任务的执行协程
        async def run_one(task: TaskNode) -> TaskResult:
            """执行单个任务的内部协程。"""
            specialist = specialists.get(task.assigned_agent)
            if not specialist:
                # 找不到分配的专家 → 返回 FAILED 结果
                return TaskResult(
                    task_id=task.id,
                    status=TaskStatus.FAILED,
                    error=f"No specialist: {task.assigned_agent}",
                )
            # 委托给对应专家执行
            return await specialist.execute(task, shared_context)

        # 并行启动所有任务，return_exceptions=True 确保单个失败不影响其他
        results = await asyncio.gather(*[run_one(t) for t in tasks], return_exceptions=True)

        # 后处理：将异常结果转换为标准的 FAILED TaskResult
        return [
            r if isinstance(r, TaskResult) else TaskResult(
                task_id=tasks[i].id,
                status=TaskStatus.FAILED,
                error=str(r),  # 异常信息作为错误输出
            )
            for i, r in enumerate(results)
        ]


class SequentialChain(CollaborationStrategy):
    """顺序链策略 —— 任务逐个执行，前一个的输出传递给后一个。

    每个任务都会收到前一个任务的输出作为额外的上下文。
    适用于需要严格顺序处理的场景，即使这些任务之间没有
    显式的 DAG 依赖关系。

    适用场景：多步骤推理、逐步深入分析等
    """

    async def execute(
        self,
        tasks: list[TaskNode],
        specialists: dict[str, Any],
        shared_context: dict[str, Any],
    ) -> list[TaskResult]:
        results: list[TaskResult] = []  # 结果累积列表
        previous_output = ""  # 上一个任务的输出，用于传递给下一个

        # 按顺序逐个处理任务列表中的每个任务
        for task in tasks:
            # 如果有前置任务的输出，将其作为额外上下文注入
            if previous_output:
                task.input_context += f"\n\nPrevious task output:\n{previous_output}"

            # 查找分配的执行专家
            specialist = specialists.get(task.assigned_agent)
            if not specialist:
                # 找不到专家 → 记录失败并继续下一个
                results.append(TaskResult(task_id=task.id, status=TaskStatus.FAILED, error="No specialist"))
                continue

            # 执行当前任务
            result = await specialist.execute(task, shared_context)
            results.append(result)

            # 如果当前任务成功，将其输出传递给下一个任务
            if result.is_success:
                previous_output = result.output

        return results


class DebateConsensus(CollaborationStrategy):
    """辩论共识策略 —— 两个不同的专家独立执行同一任务。

    两个专家分别从各自的角度处理同一任务，输出被合并为一个
    多视角的共识结果。适用于高风险决策场景，需要多方视角。

    适用场景：关键决策分析、风险评估、多角度研究等
    """

    async def execute(
        self,
        tasks: list[TaskNode],
        specialists: dict[str, Any],
        shared_context: dict[str, Any],
    ) -> list[TaskResult]:
        import asyncio

        results: list[TaskResult] = []

        for task in tasks:
            # 为当前任务类型找出两个不同的 Specialist
            # （取前两个有 role_description 属性的专家）
            specialist_list = [
                s for name, s in specialists.items()
                if hasattr(s, 'role_description')  # 只选有角色描述的专家
            ][:2]  # 最多取两个专家

            # 如果可用专家不足 2 个 → 降级为单专家执行
            if len(specialist_list) < 2:
                specialist = specialists.get(task.assigned_agent)
                if specialist:
                    result = await specialist.execute(task, shared_context)
                    results.append(result)
                continue  # 跳过辩论模式，进入下一个任务

            # 两个专家并行执行同一任务（辩论模式）
            debate_results = await asyncio.gather(
                specialist_list[0].execute(task, shared_context),
                specialist_list[1].execute(task, shared_context),
                return_exceptions=True,  # 单个失败不影响另一个
            )

            # 收集两个专家的成功输出
            outputs = []
            for r in debate_results:
                if isinstance(r, TaskResult) and r.is_success:
                    outputs.append(r.output)

            # 构建多方视角的共识结果
            consensus = (
                f"[Debate consensus]\n"
                f"Perspective A:\n{outputs[0] if len(outputs) > 0 else 'N/A'}\n\n"
                f"Perspective B:\n{outputs[1] if len(outputs) > 1 else 'N/A'}"
            )

            # 将共识结果包装为 TaskResult
            results.append(TaskResult(
                task_id=task.id,
                status=TaskStatus.COMPLETED,
                output=consensus,
            ))

        return results