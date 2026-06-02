"""SpecialistAgent 基类 —— 带工具子集的迷你 ReAct 循环。
该文件在多智能体架构中的角色：
  定义所有专家 Agent 的基类。每个 Specialist 是一个领域限定的 Agent，
  只能访问特定的工具子集。这防止了工具误用，确保每个专家专注于自己的领域。
  Specialist 通过迷你 ReAct（Think → Act → Observe）循环来执行任务。
"""

from __future__ import annotations

import time
from typing import Any

import structlog

from src.agent.state import Message, SessionState
from src.multi_agent.task import TaskNode, TaskResult, TaskStatus
from src.tools.registry import ToolRegistry

logger = structlog.get_logger(__name__)


class SpecialistAgent:
    """专家 Agent 基类 —— 在其领域内执行任务。

    每个 Specialist 具有以下特征：
    - 拥有一个角色描述（系统提示词），定义其专业领域和行为规范
    - 只能访问与其领域相关的工具子集（通过 ToolRegistry 注册）
    - 运行迷你 ReAct 循环（思考 → 行动 → 观察）
    - 最终生成一个 TaskResult

    子类需要重写 _get_system_prompt() 方法来自定义行为。

    属性：
        name:             Agent 名称（如 "ResearchAgent"）
        role_description: 角色描述文本（注入系统提示词）
        tool_registry:    该专家可用的工具注册表
        llm:              LLM 提供者实例
        max_iterations:   ReAct 循环的最大迭代次数
    """

    def __init__(
        self,
        name: str,
        role_description: str,
        tool_registry: ToolRegistry,
        llm_provider: Any,  # LLMProvider 实例
        max_iterations: int = 5,  # 默认最多 5 轮 ReAct 迭代
    ):
        self.name = name
        self.role_description = role_description
        self.tool_registry = tool_registry  # 限定工具集，只注册本领域相关工具
        self.llm = llm_provider
        self.max_iterations = max_iterations  # 防止无限循环

    async def execute(self, task: TaskNode, shared_context: dict[str, Any]) -> TaskResult:
        """使用迷你 ReAct 循环执行任务。

        ReAct 循环流程：
        Think（思考）: LLM 分析当前状态，决定是调用工具还是给出最终答案
        Act（行动）: 如果需要，调用指定的工具并获取结果
        Observe（观察）: 将工具结果反馈给 LLM，进入下一轮思考

        循环终止条件：
        - LLM 返回纯文本回复（无工具调用）→ 视为最终答案，结束循环
        - LLM 返回空内容且无工具调用 → 强制结束
        - 达到 max_iterations 上限 → 标记为 FAILED
        - 发生异常 → 标记为 FAILED

        参数：
            task:           要执行的任务节点（含描述、上下文、超时等）
            shared_context: 跨任务共享数据（当前预留，未直接使用）

        返回：
            包含执行结果或错误信息的 TaskResult
        """
        start_time = time.perf_counter()  # 记录开始时间，用于计算耗时
        messages: list[dict[str, Any]] = []  # LLM 对话消息列表
        tool_calls_made: list[dict[str, Any]] = []  # 记录所有已执行的工具调用

        # 构建系统提示词（由子类自定义）
        system_prompt = self._get_system_prompt(task)

        # 构建用户消息（包含任务描述和依赖上下文）
        user_content = self._build_user_content(task)
        messages.append({"role": "user", "content": user_content})

        logger.info("specialist.starting", agent=self.name, task_id=task.id)

        # --- ReAct 主循环：最多 max_iterations 次迭代 ---
        for iteration in range(self.max_iterations):
            try:
                # ===== THINK（思考）阶段 =====
                # 获取当前可用的工具定义（OpenAI 格式）
                tool_defs = self.tool_registry.to_openai_format()
                # 调用 LLM，传入对话历史和可用工具
                response = await self.llm.chat(
                    messages=messages,
                    system=system_prompt,
                    tools=tool_defs if tool_defs else None,  # 有工具时才传入
                )

                # ===== 终止判断：LLM 返回纯文本（无工具调用）= 最终答案 =====
                if response.content and not response.tool_calls:
                    elapsed_ms = (time.perf_counter() - start_time) * 1000
                    logger.info("specialist.completed", agent=self.name, task_id=task.id, iterations=iteration + 1)
                    return TaskResult(
                        task_id=task.id,
                        status=TaskStatus.COMPLETED,
                        output=response.content,
                        duration_ms=elapsed_ms,
                        iterations=iteration + 1,
                        tool_calls=tool_calls_made,
                    )

                # ===== ACT（行动）阶段：LLM 请求了工具调用 =====
                if response.tool_calls:
                    # 将 assistant 的工具调用请求添加到消息历史
                    messages.append({
                        "role": "assistant",
                        "content": response.content or "",
                        "tool_calls": [
                            {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": tc.arguments}}
                            for tc in response.tool_calls
                        ],
                    })

                    # 逐个执行请求的工具调用
                    for tc in response.tool_calls:
                        tool = self.tool_registry.get(tc.name)  # 查找工具
                        if tool:
                            try:
                                # 执行工具并获取结果
                                result = await tool.execute(**tc.arguments)
                                # 记录工具调用历史（截取前 500 字符）
                                tool_calls_made.append({"tool": tc.name, "arguments": tc.arguments, "result": str(result)[:500]})

                                # ===== OBSERVE（观察）阶段：将工具结果反馈给 LLM =====
                                messages.append({
                                    "role": "tool",
                                    "tool_call_id": tc.id,
                                    "content": str(result),
                                })
                            except Exception as e:
                                # 工具执行异常 → 将错误信息反馈给 LLM，让其自行处理
                                messages.append({
                                    "role": "tool",
                                    "tool_call_id": tc.id,
                                    "content": f"Error: {e}",
                                })
                        else:
                            # 工具不在本 Specialist 的注册表中 → 告知 LLM 不可用
                            messages.append({
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": f"Tool '{tc.name}' not available to {self.name}",
                            })

                # ===== 边界情况：无工具调用也无内容 = 空响应 =====
                else:
                    elapsed_ms = (time.perf_counter() - start_time) * 1000
                    return TaskResult(
                        task_id=task.id,
                        status=TaskStatus.COMPLETED,
                        output="No information found for this task.",
                        duration_ms=elapsed_ms,
                        iterations=iteration + 1,
                        tool_calls=tool_calls_made,
                    )

            except Exception as e:
                # 单次迭代中发生未预期的异常 → 直接标记 FAILED
                logger.error("specialist.iteration_error", agent=self.name, error=str(e), iteration=iteration)
                elapsed_ms = (time.perf_counter() - start_time) * 1000
                return TaskResult(
                    task_id=task.id,
                    status=TaskStatus.FAILED,
                    error=f"{type(e).__name__}: {e}",
                    duration_ms=elapsed_ms,
                    iterations=iteration + 1,
                    tool_calls=tool_calls_made,
                )

        # --- 循环耗尽：达到 max_iterations 上限仍未完成 ---
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        return TaskResult(
            task_id=task.id,
            status=TaskStatus.FAILED,
            error=f"Max iterations ({self.max_iterations}) reached",
            duration_ms=elapsed_ms,
            iterations=self.max_iterations,
            tool_calls=tool_calls_made,  # 即使失败也保留工具调用记录，便于调试
        )

    def _get_system_prompt(self, task: TaskNode) -> str:
        """构建该 Specialist 的系统提示词。

        子类应重写此方法以添加领域特定的行为指引。

        参数：
            task: 当前任务节点

        返回：
            系统提示词字符串
        """
        return f"""You are {self.name}, a specialist AI agent.

{self.role_description}

You are executing a specific task as part of a larger analysis.
Focus only on your assigned task. Be thorough but concise.
Provide your findings in a clear, structured format.

Important: Use the tools available to you. After gathering information,
synthesize it into a clear, actionable response."""

    def _build_user_content(self, task: TaskNode) -> str:
        """构建发送给 LLM 的用户消息内容。

        组合以下信息：
        1. 任务描述 —— 告诉 Specialist 需要做什么
        2. 期望输出格式 —— 帮助 Specialist 聚焦输出方向
        3. 来自前置依赖任务的上下文 —— 传递上游任务的执行结果

        参数：
            task: 当前任务节点

        返回：
            完整的用户消息字符串
        """
        parts = [f"Your task: {task.description}"]

        if task.expected_output:
            parts.append(f"\nExpected output format: {task.expected_output}")

        # 如果有来自依赖任务的上下文，将其注入消息中
        if task.input_context:
            parts.append(f"\nContext from previous tasks:\n{task.input_context}")

        return "\n".join(parts)