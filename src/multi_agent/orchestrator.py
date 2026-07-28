"""OrchestratorEngine —— 多智能体协作的顶层入口。
该文件在多智能体架构中的角色：
  作为整个多智能体系统的协调入口，将所有核心组件连接在一起：
  - SupervisorAgent（规划 + 综合）
  - SpecialistAgents（研究、数据、浏览器等专家）
  - TaskGraphEngine（DAG 执行引擎）
  - MessageBus（Agent 间通信消息总线）

使用示例：
    orchestrator = OrchestratorEngine(llm)
    result = await orchestrator.execute("Should CloudMetrics enter the SE Asian market?")
    print(result["response"])
"""

from __future__ import annotations

import time
from typing import Any

import structlog

from src.multi_agent.task import TaskGraph, TaskResult, TaskStatus
from src.multi_agent.task_graph import TaskGraphEngine
from src.multi_agent.supervisor import SupervisorAgent
from src.multi_agent.specialist import SpecialistAgent
from src.multi_agent.specialists.research import ResearchAgent
from src.multi_agent.specialists.data import DataAgent
from src.multi_agent.specialists.browser import BrowserAgent
from src.multi_agent.message_bus import MessageBus, AgentMessage, MessageType

logger = structlog.get_logger(__name__)


class OrchestratorEngine:
    """顶层多智能体协作编排引擎。

    完整执行流程（三阶段）：
        1. 用户提交复杂目标
        2. SupervisorAgent.plan() → 生成 TaskGraph DAG
        3. TaskGraphEngine.execute() → 通过各个 Specialist 执行所有任务
        4. SupervisorAgent.synthesize() → 综合生成连贯的最终回答

    属性：
        llm:               LLM 提供者实例，传递给所有子组件
        supervisor:        负责规划和综合的 SupervisorAgent
        graph_engine:      负责 DAG 拓扑执行的任务图引擎
        message_bus:       用于 Agent 间通信的消息总线
        specialists:       已注册的专家 Agent 名称 → 实例映射
        total_executions:  累计执行次数计数器
        total_tasks:       累计执行任务数计数器
    """

    def __init__(self, llm_provider: Any, enable_browser: bool = False):
        self.llm = llm_provider

        # --- 核心组件初始化 ---
        self.supervisor = SupervisorAgent(llm_provider)  # 规划与综合
        self.graph_engine = TaskGraphEngine()  # DAG 执行引擎
        self.message_bus = MessageBus()  # 消息总线（发布-订阅模式）

        # --- 注册默认 Specialist ---
        # Research 和 Data 专家始终可用，Browser 专家按需启用
        self.specialists: dict[str, SpecialistAgent] = {
            "research": ResearchAgent(llm_provider),  # 网络搜索研究专家
            "data": DataAgent(llm_provider),  # 数据分析计算专家
        }

        # Browser 专家需要额外的浏览器依赖，默认不启用
        if enable_browser:
            self.specialists["browser"] = BrowserAgent(llm_provider)

        # --- 执行统计计数器 ---
        self.total_executions = 0  # 总执行次数
        self.total_tasks = 0  # 总任务数

    def register_specialist(self, name: str, specialist: SpecialistAgent) -> None:
        """注册一个自定义专家 Agent。

        注册后，该专家即可被 SupervisorAgent 在规划时分配给特定任务，
        并在消息总线中订阅以接收 Agent 间消息。

        参数：
            name:       专家名称（如 "legal_expert"、"finance_analyst"）
            specialist: SpecialistAgent 实例
        """
        self.specialists[name] = specialist
        self.message_bus.subscribe(name)  # 在消息总线中订阅该专家的通信频道
        logger.info("orchestrator.specialist_registered", name=name)

    async def execute(
        self,
        goal: str,
        session_id: str | None = None,
        max_total_timeout: float = 300.0,  # 默认总超时 5 分钟
    ) -> dict[str, Any]:
        """使用多智能体协作执行一个复杂目标。

        三阶段执行流程，每阶段都有独立的超时保护：
        阶段 1（规划）: 最多 30 秒
        阶段 2（执行）: 使用剩余时间
        阶段 3（综合）: 最多 60 秒

        参数：
            goal:              用户用自然语言描述的复杂目标
            session_id:        可选的会话标识符（用于追踪和日志）
            max_total_timeout: 最大总执行时间（秒），默认 300 秒

        返回：
            包含以下字段的字典：
            - response:    综合后的最终回答文本
            - goal:        用户原始目标
            - task_graph:  生成的任务 DAG
            - results:     所有任务的执行结果
            - metrics:     各阶段耗时统计
            - session_id:  会话 ID
        """
        start_time = time.perf_counter()  # 记录总体开始时间
        self.total_executions += 1  # 计数器递增

        logger.info("orchestrator.starting", goal=goal[:100])
        print(f"[TRACE][orchestrator] === 多Agent协作启动 === | 目标={goal[:80]}")

        # ============================================================
        # 阶段 1：规划 —— SupervisorAgent 将目标分解为 TaskGraph
        # ============================================================
        plan_start = time.perf_counter()
        available_agents = list(self.specialists.keys())  # 获取当前可用的专家列表

        import asyncio
        try:
            # 规划阶段有 30 秒超时保护
            task_graph = await asyncio.wait_for(
                self.supervisor.plan(goal, available_agents),
                timeout=30.0,  # 规划最长 30 秒
            )
        except asyncio.TimeoutError:
            # 规划超时 → 无法继续，返回错误
            logger.error("orchestrator.plan_timeout")
            return {"response": "Planning timed out. Please simplify your request.", "error": "plan_timeout"}
        except Exception as e:
            # 规划异常 → 无法继续，返回错误
            logger.error("orchestrator.plan_error", error=str(e))
            return {"response": f"Failed to create plan: {e}", "error": "plan_error"}

        plan_duration = (time.perf_counter() - plan_start) * 1000  # 规划阶段耗时（毫秒）
        print(f"[TRACE][orchestrator] 阶段1-规划完成 | 任务数={len(task_graph.tasks)} | 耗时={plan_duration:.0f}ms")
        for t in task_graph.tasks:
            print(f"[TRACE][orchestrator]   任务 {t.id}: agent={t.assigned_agent} | 依赖={t.dependencies} | 描述={t.description[:60]}")

        # --- 验证生成的 TaskGraph ---
        problems = task_graph.validate()
        if problems:
            # 记录问题但不阻止执行（尝试修复）
            logger.warning("orchestrator.graph_problems", problems=problems)

        # ============================================================
        # 阶段 2：执行 —— TaskGraphEngine 分层并行执行所有任务
        # ============================================================
        exec_start = time.perf_counter()
        try:
            # 计算剩余可用时间
            remaining = max_total_timeout - (time.perf_counter() - start_time)
            if remaining <= 0:
                # 时间已耗尽
                return {"response": "Total timeout exceeded before execution.", "error": "total_timeout"}

            # 执行 DAG，使用剩余时间作为超时限制
            results = await asyncio.wait_for(
                self.graph_engine.execute(task_graph, self.specialists),
                timeout=remaining,  # 动态超时：总时间 - 已用时间
            )
        except asyncio.TimeoutError:
            # 执行超时 → 所有任务标记为 FAILED
            logger.error("orchestrator.execution_timeout")
            results = {
                t.id: TaskResult(task_id=t.id, status=TaskStatus.FAILED, error="Total execution timeout")
                for t in task_graph.tasks
            }
        except Exception as e:
            # 执行异常 → 返回空结果
            logger.error("orchestrator.execution_error", error=str(e))
            results = {}

        exec_duration = (time.perf_counter() - exec_start) * 1000  # 执行阶段耗时（毫秒）
        completed_count = sum(1 for r in results.values() if r.is_success)
        failed_count = sum(1 for r in results.values() if r.is_failed)
        print(f"[TRACE][orchestrator] 阶段2-执行完成 | 成功={completed_count} 失败={failed_count} | 耗时={exec_duration:.0f}ms")
        for tid, r in results.items():
            status_icon = "OK" if r.is_success else "FAIL"
            print(f"[TRACE][orchestrator]   结果 {tid}: [{status_icon}] 耗时={r.duration_ms:.0f}ms | 输出长度={len(r.output or '')}")

        # ============================================================
        # 阶段 3：综合 —— SupervisorAgent 将所有结果合成为最终答案
        # ============================================================
        synth_start = time.perf_counter()
        try:
            # 综合阶段有 60 秒超时保护
            response = await asyncio.wait_for(
                self.supervisor.synthesize(goal, task_graph, results),
                timeout=60.0,  # 综合最长 60 秒
            )
        except asyncio.TimeoutError:
            # 综合超时 → 返回降级消息
            response = "Synthesis timed out. Partial results are available below."
        except Exception as e:
            # 综合异常 → 返回错误消息
            logger.error("orchestrator.synthesis_error", error=str(e))
            response = f"Synthesis failed: {e}"

        synth_duration = (time.perf_counter() - synth_start) * 1000  # 综合阶段耗时（毫秒）
        total_duration = (time.perf_counter() - start_time) * 1000  # 总耗时（毫秒）
        print(f"[TRACE][orchestrator] 阶段3-综合完成 | 回答长度={len(response)} | 耗时={synth_duration:.0f}ms | 总耗时={total_duration:.0f}ms")

        # --- 统计执行指标 ---
        completed_tasks = sum(1 for r in results.values() if r.is_success)  # 成功完成的任务数
        failed_tasks = sum(1 for r in results.values() if r.is_failed)  # 失败的任务数
        self.total_tasks += len(task_graph.tasks)  # 累计任务计数器

        # 记录完整的执行日志
        logger.info(
            "orchestrator.complete",
            goal=goal[:80],
            tasks_total=len(task_graph.tasks),
            tasks_completed=completed_tasks,
            tasks_failed=failed_tasks,
            plan_ms=plan_duration,
            exec_ms=exec_duration,
            synth_ms=synth_duration,
            total_ms=total_duration,
        )

        # 返回包含所有信息的结构化结果
        return {
            "response": response,  # 最终回答文本
            "goal": goal,  # 原始目标
            "task_graph": task_graph,  # 任务 DAG
            "results": results,  # 所有任务结果
            "metrics": {
                "total_tasks": len(task_graph.tasks),
                "completed_tasks": completed_tasks,
                "failed_tasks": failed_tasks,
                "plan_duration_ms": plan_duration,
                "execution_duration_ms": exec_duration,
                "synthesis_duration_ms": synth_duration,
                "total_duration_ms": total_duration,
            },
            "session_id": session_id,
        }

    def get_available_agents(self) -> list[dict[str, Any]]:
        """列出所有已注册的 Specialist 及其能力。

        用于前端展示或 API 查询，让用户了解当前可用的专家类型。

        返回：
            包含每个专家的名称、角色描述和可用工具列表的字典列表
        """
        return [
            {
                "name": name,
                "role": agent.role_description[:100],  # 角色描述（截取前 100 字符）
                "tools": agent.tool_registry.list_names(),  # 该专家可用的工具名称列表
            }
            for name, agent in self.specialists.items()
        ]