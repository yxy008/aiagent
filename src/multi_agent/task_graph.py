"""TaskGraphEngine —— 基于拓扑分层的 DAG 任务图执行引擎。
该文件在多智能体架构中的角色：
  接收 SupervisorAgent 生成的 TaskGraph，将其按拓扑关系分层，
  逐层并行执行所有任务。是连接"规划"与"执行"的核心桥梁。

核心算法流程：
1. 验证 DAG 图的完整性（环路检测、缺失依赖检查）
2. 拓扑排序 → 将任务划分为多个层级
3. 逐层执行：同层任务通过 asyncio.gather 并行执行
4. 完成后：将结果作为 input_context 注入到下游依赖任务
5. 失败处理：重试 → 重新分配 → 升级
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from typing import Any

import structlog

from src.multi_agent.task import TaskGraph, TaskNode, TaskResult, TaskStatus

logger = structlog.get_logger(__name__)


class TaskGraphEngine:
    """基于拓扑分层的 DAG 任务图并行执行引擎。

    核心概念：
    - "层级"（Level）：一组依赖关系全部已满足的任务集合
    - 同层任务之间没有依赖关系，可以安全地并行执行
    - 每层执行完毕后，下一层任务才能开始（层间串行，层内并行）

    属性：
        max_parallel: 每层最大并行任务数（用于限制并发）
    """

    def __init__(self, max_parallel: int = 10):
        self.max_parallel = max_parallel  # 最大并行数，防止资源过载

    def topological_levels(self, graph: TaskGraph) -> list[list[TaskNode]]:
        """将任务图按拓扑关系划分为多个并行执行层级。

        算法说明（Kahn 算法的变体，按层级分组）：
        1. 计算每个节点的入度（in_degree）—— 即未完成的依赖数量
        2. 每轮找出所有入度为 0 的节点，它们构成一个层级
        3. 移除这些节点，并将依赖它们的节点的入度减 1
        4. 重复直到没有剩余节点

        层级划分示例：
        Level 0: 无依赖的任务（根任务）
        Level 1: 仅依赖 Level 0 结果的任务
        Level 2: 仅依赖 Level 0-1 结果的任务
        以此类推。

        参数：
            graph: 要分层处理的任务 DAG 图

        返回：
            层级列表，每个层级是一个 TaskNode 列表
        """
        # --- 步骤 1：初始化入度和依赖关系映射 ---
        in_degree: dict[str, int] = {}  # 任务 ID → 当前入度（未完成的依赖数）
        dependents: dict[str, list[str]] = defaultdict(list)  # 任务 ID → 依赖它的任务 ID 列表（反向边）

        for task in graph.tasks:
            in_degree[task.id] = len(task.dependencies)  # 入度 = 依赖任务的数量
            for dep_id in task.dependencies:
                dependents[dep_id].append(task.id)  # 记录"谁依赖了我"

        # --- 步骤 2：迭代移除入度为 0 的节点，逐层分组 ---
        levels: list[list[TaskNode]] = []  # 存储所有层级
        remaining = set(t.id for t in graph.tasks)  # 尚未分层的任务 ID 集合

        while remaining:
            # 找所有入度为 0 的节点（所有依赖都已满足）
            current_level_ids = [tid for tid in remaining if in_degree.get(tid, 0) == 0]

            if not current_level_ids:
                # 理论上不应该发生（valid graph 无环路），用于防御性编程
                logger.error("task_graph.stuck", remaining=list(remaining))
                break

            # 将当前层级的节点收集起来
            current_level = [graph.get_task(tid) for tid in current_level_ids if graph.get_task(tid)]
            levels.append(current_level)

            # 移除当前层级的节点，并将依赖它们的节点的入度减 1
            for tid in current_level_ids:
                remaining.discard(tid)  # 从剩余集合中移除
                for dep_id in dependents.get(tid, []):
                    # 入度减 1（但不会低于 0，防止异常数据）
                    in_degree[dep_id] = max(0, in_degree.get(dep_id, 1) - 1)

        return levels

    async def execute(
        self,
        graph: TaskGraph,
        specialists: dict[str, Any],  # Dict[str, SpecialistAgent] —— 专家名称到实例的映射
    ) -> dict[str, TaskResult]:
        """执行完整的任务图。

        执行流程：
        1. 验证图的完整性
        2. 进行拓扑分层
        3. 逐层并行执行任务
        4. 每层执行前将前置依赖结果注入 input_context
        5. 汇总并返回所有任务结果

        参数：
            graph:       待执行的任务 DAG 图
            specialists: 专家名称 → SpecialistAgent 实例的映射字典

        返回：
            任务 ID → TaskResult 的结果字典
        """
        # --- 阶段 1：验证 DAG 图 ---
        problems = graph.validate()
        if problems:
            logger.error("task_graph.invalid", problems=problems)
            # 如果图无效，将所有任务标记为 FAILED 并立即返回
            return {
                t.id: TaskResult(task_id=t.id, status=TaskStatus.FAILED, error="; ".join(problems))
                for t in graph.tasks
            }

        # --- 阶段 2：拓扑分层 ---
        levels = self.topological_levels(graph)
        results: dict[str, TaskResult] = {}  # 任务 ID → 执行结果
        shared_context: dict[str, Any] = {}  # 跨任务共享的上下文数据（预留扩展）

        logger.info("task_graph.executing", goal=graph.goal, levels=len(levels), tasks=len(graph.tasks))
        print(f"[TRACE][task_graph] DAG执行开始 | 目标={graph.goal[:60]} | 层级数={len(levels)} | 任务数={len(graph.tasks)}")

        # --- 阶段 3：逐层执行 ---
        for level_idx, level in enumerate(levels):
            logger.info("task_graph.level_start", level=level_idx, tasks=[t.id for t in level])
            print(f"[TRACE][task_graph] --- Level {level_idx} 开始 | 任务={[t.id for t in level]} (并行执行) ---")

            # --- 步骤 3a：为当前层的每个任务构建输入上下文 ---
            # 从已完成任务的 results 中提取依赖任务的输出，注入到 input_context
            for task in level:
                # 收集该任务所有依赖的执行结果
                dep_results = {dep_id: results.get(dep_id) for dep_id in task.dependencies}
                # 构建包含依赖结果的上下文文本
                task.input_context = self._build_context(task, dep_results, shared_context)

            # --- 步骤 3b：收集本层所有可执行的任务协程 ---
            level_tasks = []  # 本层需要执行的协程列表
            for task in level:
                specialist = specialists.get(task.assigned_agent)
                if specialist:
                    # 找到对应的专家，加入执行队列
                    level_tasks.append(self._execute_task(task, specialist, shared_context))
                else:
                    # 找不到专家 → 直接标记为 FAILED
                    logger.error("task_graph.no_specialist", task_id=task.id, agent=task.assigned_agent)
                    results[task.id] = TaskResult(
                        task_id=task.id,
                        status=TaskStatus.FAILED,
                        error=f"No specialist for '{task.assigned_agent}'",
                    )

            # --- 步骤 3c：并行执行本层所有任务 ---
            if level_tasks:
                # asyncio.gather 并行启动所有任务，return_exceptions=True 确保单个失败不影响其他
                print(f"[TRACE][task_graph] Level {level_idx} asyncio.gather 启动 {len(level_tasks)} 个任务...")
                level_results = await asyncio.gather(*level_tasks, return_exceptions=True)
                for i, result in enumerate(level_results):
                    if isinstance(result, Exception):
                        # 异常情况：将异常转换为 FAILED 的 TaskResult
                        task = level[i]
                        logger.error("task_graph.task_exception", task_id=task.id, error=str(result))
                        results[task.id] = TaskResult(
                            task_id=task.id,
                            status=TaskStatus.FAILED,
                            error=str(result),
                        )
                    else:
                        results[result.task_id] = result

            # --- 步骤 3d：记录本层失败的任务 ---
            for task in level:
                if task.id in results and results[task.id].is_failed:
                    logger.warning("task_graph.task_failed", task_id=task.id, error=results[task.id].error)

        # --- 阶段 4：记录执行汇总 ---
        completed = sum(1 for r in results.values() if r.is_success)  # 成功任务数
        failed = sum(1 for r in results.values() if r.is_failed)  # 失败任务数
        logger.info("task_graph.complete", completed=completed, failed=failed, total=len(results))

        return results

    async def _execute_task(
        self,
        task: TaskNode,
        specialist: Any,  # SpecialistAgent 实例
        shared_context: dict[str, Any],
    ) -> TaskResult:
        """执行单个任务，包含重试逻辑。

        重试策略：
        - task.max_retries 控制最大重试次数（默认 2 次）
        - 每次重试之间使用指数退避（2^attempt 秒）
        - 超时使用 asyncio.wait_for 控制

        参数：
            task:           要执行的任务节点
            specialist:     分配执行的专家 Agent 实例
            shared_context: 跨任务的共享上下文

        返回：
            包含执行结果或错误信息的 TaskResult
        """
        start_time = time.perf_counter()  # 记录开始时间
        last_error = ""  # 记录最后一次错误信息

        # 重试循环：最多 max_retries + 1 次尝试（首次 + 重试次数）
        for attempt in range(task.max_retries + 1):
            try:
                if attempt > 0:
                    # 非首次尝试 → 正在重试
                    logger.info("task_graph.retrying", task_id=task.id, attempt=attempt)
                    task.status = TaskStatus.RETRYING  # 更新状态为重试中

                task.status = TaskStatus.RUNNING  # 更新状态为执行中
                # 使用 asyncio.wait_for 设置超时限制
                result = await asyncio.wait_for(
                    specialist.execute(task, shared_context),
                    timeout=task.timeout_seconds,  # 超时时间
                )

                elapsed_ms = (time.perf_counter() - start_time) * 1000  # 计算总耗时

                # 如果 specialist 返回了 TaskResult，直接使用
                if isinstance(result, TaskResult):
                    result.duration_ms = elapsed_ms
                    return result

                # 否则将结果包装为成功的 TaskResult
                return TaskResult(
                    task_id=task.id,
                    status=TaskStatus.COMPLETED,
                    output=str(result),
                    duration_ms=elapsed_ms,
                )

            except asyncio.TimeoutError:
                # 超时异常处理
                last_error = f"Task timed out after {task.timeout_seconds}s"
                logger.warning("task_graph.timeout", task_id=task.id, timeout=task.timeout_seconds)
            except Exception as e:
                # 通用异常处理
                last_error = f"{type(e).__name__}: {e}"
                logger.error("task_graph.task_error", task_id=task.id, error=str(e), attempt=attempt)

                # 如果还有重试机会，使用指数退避等待后重试
                if attempt < task.max_retries:
                    backoff = 2 ** attempt  # 指数退避：1s, 2s, 4s, ...
                    await asyncio.sleep(backoff)

        # 所有重试都失败了 → 返回 FAILED 结果
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        return TaskResult(
            task_id=task.id,
            status=TaskStatus.FAILED,
            error=last_error,
            duration_ms=elapsed_ms,
        )

    def _build_context(
        self,
        task: TaskNode,
        dep_results: dict[str, TaskResult | None],  # 依赖任务 ID → 结果
        shared_context: dict[str, Any],
    ) -> str:
        """从依赖任务的结果中构建输入上下文文本。

        上下文内容包括：
        1. 当前任务的描述
        2. 期望的输出格式
        3. 所有成功完成的依赖任务的输出内容

        这些信息被注入到 task.input_context 中，供 Specialist 在执行时参考。

        参数：
            task:           当前任务节点
            dep_results:    依赖任务 ID → TaskResult（或 None）的映射
            shared_context: 全局共享上下文

        返回：
            组合后的上下文字符串
        """
        parts = []  # 上下文片段列表

        # 添加任务自身描述
        if task.description:
            parts.append(f"Task: {task.description}")

        # 添加期望输出描述（帮助 Specialist 聚焦输出格式）
        if task.expected_output:
            parts.append(f"Expected output: {task.expected_output}")

        # 遍历所有依赖任务，提取成功完成的依赖输出
        for dep_id, result in dep_results.items():
            if result and result.is_success:
                # 用分隔线标出不同依赖任务的结果
                parts.append(f"\n--- Results from '{dep_id}' ---\n{result.output}")

        return "\n".join(parts)