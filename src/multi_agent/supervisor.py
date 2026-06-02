"""SupervisorAgent —— 基于 LLM 的任务分解与结果综合。
该文件在多智能体架构中的角色：
  SupervisorAgent 是整个多智能体系统的"管理者"，承担两项核心职责：
  1. 将用户的复杂目标分解为可并行执行的 TaskGraph（任务 DAG）
  2. 在所有 Specialist 执行完毕后，综合各自的产出生成连贯的最终答案

它不直接执行工具 —— 只负责规划和综合。
"""

from __future__ import annotations

import json
import time
from typing import Any

import structlog

from src.multi_agent.task import TaskGraph, TaskNode, TaskResult

logger = structlog.get_logger(__name__)


class SupervisorAgent:
    """基于 LLM 的任务规划与结果综合代理。

    负责将用户的复杂目标分解为带依赖关系的 TaskGraph DAG，
    并在所有子任务执行完成后将结果综合为连贯的最终回答。

    使用 LLM 的结构化输出（JSON Schema 约束）来分解用户目标，
    生成可并行的带依赖关系的子任务。

    属性：
        llm:   LLM 提供者实例，用于规划和综合的 LLM 调用
        model: 可选的模型名称（如果为 None 则使用提供者的默认模型）
    """

    def __init__(self, llm_provider: Any, model: str | None = None):
        self.llm = llm_provider  # LLM 调用接口
        self.model = model  # 指定模型（可选）

    async def plan(self, goal: str, available_agents: list[str] | None = None) -> TaskGraph:
        """将用户目标分解为可执行的 TaskGraph。

        使用 LLM 分析目标、确定所需的子任务、识别任务间的依赖关系，
        生成一个结构化的 TaskGraph。如果 LLM 规划失败，自动降级为
        简单的单任务图。

        参数：
            goal:             用户用自然语言描述的复杂目标
            available_agents: 可用的 Specialist 名称列表（如 ["research", "data"]），
                              默认为全部三种专家

        返回：
            包含任务和依赖关系的 TaskGraph
        """
        if available_agents is None:
            available_agents = ["research", "data", "browser"]  # 默认三种专家都可用

        # 构建规划提示词，告诉 LLM 如何分解目标
        planning_prompt = self._build_planning_prompt(goal, available_agents)

        try:
            # 调用 LLM 进行任务规划
            response = await self.llm.chat(
                messages=[{"role": "user", "content": planning_prompt}],
                system=self._get_planner_system_prompt(),
                tools=None,  # 规划阶段不需要工具调用
            )

            # 将 LLM 返回的 JSON 解析为 TaskGraph
            task_graph = self._parse_plan(response.content, goal)
            logger.info("supervisor.plan_created", goal=goal[:80], tasks=len(task_graph.tasks))
            return task_graph

        except Exception as e:
            # LLM 调用或解析失败 → 降级为单任务兜底图
            logger.error("supervisor.plan_failed", error=str(e))
            return TaskGraph(
                goal=goal,
                tasks=[
                    TaskNode(
                        id="t1",
                        description=goal,  # 将整个目标作为单一 research 任务
                        assigned_agent="research",
                        expected_output="Comprehensive answer to the user's question",
                    )
                ],
            )

    async def synthesize(
        self,
        goal: str,
        graph: TaskGraph,
        results: dict[str, TaskResult],
    ) -> str:
        """综合所有任务结果生成连贯的最终回答。

        将所有 Specialist 的输出整理成结构化摘要，然后调用 LLM
        将其合成为一份全面的分析报告。如果 LLM 合成失败，降级为
        直接拼接原始结果。

        参数：
            goal:    用户的原始目标
            graph:   已执行的任务 DAG 图（用于了解任务结构）
            results: 任务 ID → TaskResult 的结果字典

        返回：
            综合后的自然语言回答
        """
        # --- 阶段 1：构建所有任务结果的结构化摘要 ---
        findings_parts = ["Task execution results:\n"]  # 摘要片段列表
        for task in graph.tasks:
            result = results.get(task.id)
            if result and result.is_success:
                # 成功任务：提取其输出（最多 500 字符）
                findings_parts.append(f"### {task.id}: {task.description}")
                findings_parts.append(f"Output: {result.output[:500]}")
                findings_parts.append(f"Duration: {result.duration_ms:.0f}ms\n")
            elif result:
                # 失败任务：记录错误信息
                findings_parts.append(f"### {task.id}: {task.description}")
                findings_parts.append(f"FAILED: {result.error}\n")

        findings = "\n".join(findings_parts)

        # --- 阶段 2：构建合成提示词 ---
        synth_prompt = f"""Original goal: {goal}

{findings}

Please synthesize a comprehensive, well-structured response that answers the original goal.
- Integrate findings from all tasks
- Highlight key insights and data points
- Note any gaps or limitations in the research
- Provide actionable recommendations where appropriate
- Use clear section headers and bullet points"""

        # --- 阶段 3：调用 LLM 进行综合 ---
        try:
            response = await self.llm.chat(
                messages=[{"role": "user", "content": synth_prompt}],
                system="You are a senior analyst synthesizing research findings into a comprehensive report. Be thorough, objective, and well-structured.",
                tools=None,  # 综合阶段不需要工具
            )
            return response.content or "Unable to synthesize results."
        except Exception as e:
            # LLM 合成失败 → 降级为直接拼接原始结果
            logger.error("supervisor.synthesis_failed", error=str(e))
            raw = [f"# Analysis Results for: {goal}\n"]
            for task in graph.tasks:
                result = results.get(task.id)
                if result and result.is_success:
                    raw.append(f"## {task.description}\n{result.output}\n")
            return "\n".join(raw)

    def _get_planner_system_prompt(self) -> str:
        """生成任务规划的系统提示词。

        定义 LLM 在规划阶段的行为规范、输出格式（JSON Task Graph），
        以及任务分解的核心规则。

        返回：
            规划器的系统提示词字符串
        """
        return """You are a task planning specialist. Your job is to decompose complex goals into parallelizable subtasks.

For any goal, create a plan as a JSON Task Graph with this structure:
{
  "goal": "The original goal",
  "tasks": [
    {
      "id": "t1",
      "description": "Detailed description of what this task should accomplish",
      "assigned_agent": "research",
      "dependencies": [],
      "priority": 1,
      "expected_output": "What specific information or result this task should produce"
    }
  ]
}

Rules:
- Each task ID must be unique (t1, t2, t3, ...)
- Available agents: "research" (web search), "data" (calculator + stocks + weather), "browser" (web interaction)
- "research" agent is for information gathering, searching, finding facts
- "data" agent is for calculations, financial analysis, stock data, numerical work
- "browser" agent is for navigating specific websites, extracting detailed content
- Dependencies: a task can only depend on tasks with LOWER IDs (t3 can depend on t1, t2)
- Tasks without dependencies can run in parallel
- Break complex research into multiple parallel research tasks for better coverage
- Maximum 2 levels of dependencies
- Important: assign the RIGHT agent type to each task based on what it needs to do
- Output ONLY the JSON, no other text"""

    def _build_planning_prompt(self, goal: str, available_agents: list[str]) -> str:
        """构建发送给 LLM 的规划请求提示词。

        参数：
            goal:             用户目标
            available_agents: 可用的专家列表

        返回：
            完整的规划提示词字符串
        """
        agents_desc = ", ".join(available_agents)  # 将专家列表转为逗号分隔的字符串
        return f"""Decompose this goal into a task graph:

GOAL: {goal}

Available specialists: {agents_desc}

Break this down into 3-6 specific, actionable subtasks.
Tasks that can run in parallel should have NO dependencies on each other.
Tasks that need results from other tasks should list those task IDs in dependencies.
Make sure each task is assigned to the MOST appropriate specialist agent."""

    def _parse_plan(self, llm_output: str, goal: str) -> TaskGraph:
        """将 LLM 的 JSON 输出解析为 TaskGraph 对象。

        具备容错能力：能处理 markdown 代码块包裹的 JSON、
        嵌入在文本中的 JSON 对象等非标准格式。解析失败时降级
        为兜底图。

        参数：
            llm_output: LLM 返回的原始文本
            goal:       用户原始目标

        返回：
            解析后的 TaskGraph 对象
        """
        text = llm_output.strip()

        # --- 容错处理 1：去除 markdown 代码块标记 ---
        # 处理形如 ```json ... ``` 的格式
        if text.startswith("```"):
            first_nl = text.find("\n")  # 找到第一行结束位置
            if first_nl > 0:
                text = text[first_nl + 1:]  # 去掉开头的 ```json 行
            else:
                text = text[3:]  # 去掉开头的 ```
        if text.endswith("```"):
            text = text[:-3]  # 去掉结尾的 ```
        text = text.strip()

        # --- 尝试直接 JSON 解析 ---
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # --- 容错处理 2：用正则提取文本中的 JSON 对象 ---
            import re
            # 尝试匹配最外层的大括号对
            match = re.search(r'\{.*\}', text, re.DOTALL)
            if match:
                try:
                    data = json.loads(match.group())
                except json.JSONDecodeError:
                    return self._fallback_graph(goal)  # 解析仍然失败 → 兜底
            else:
                return self._fallback_graph(goal)  # 找不到 JSON → 兜底

        # --- 将 JSON 数据转换为 TaskNode 列表 ---
        tasks = []
        for t_data in data.get("tasks", []):
            task = TaskNode(
                id=t_data.get("id", f"t{len(tasks)+1}"),  # 缺省 ID 时自动生成
                description=t_data.get("description", ""),
                assigned_agent=t_data.get("assigned_agent", "research"),  # 缺省用 research
                dependencies=t_data.get("dependencies", []),
                priority=t_data.get("priority", 1),
                expected_output=t_data.get("expected_output", ""),
            )
            tasks.append(task)

        return TaskGraph(
            goal=data.get("goal", goal),  # JSON 可能包含修正后的 goal
            tasks=tasks,
            metadata={"raw_plan": data},  # 保留原始规划数据用于调试
        )

    def _fallback_graph(self, goal: str) -> TaskGraph:
        """当 LLM 规划解析失败时，创建最小化的兜底图。

        兜底策略：创建一个两任务的简单串行图：
        - t1: 使用 research 专家研究目标
        - t2: 使用 data 专家基于研究结果进行分析（依赖 t1）

        参数：
            goal: 用户原始目标

        返回：
            最小化的兜底 TaskGraph
        """
        return TaskGraph(
            goal=goal,
            tasks=[
                TaskNode(
                    id="t1",
                    description=f"Research: {goal}",
                    assigned_agent="research",
                    expected_output="Comprehensive findings on the topic",
                ),
                TaskNode(
                    id="t2",
                    description=f"Analyze findings and provide recommendations",
                    assigned_agent="data",
                    dependencies=["t1"],  # 依赖 t1 的研究结果
                    expected_output="Analysis with data and recommendations",
                ),
            ],
        )