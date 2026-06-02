"""多智能体故障恢复策略 —— recovery chain。
该文件在多智能体架构中的角色：
  当 Specialist 执行任务失败时，提供结构化的故障恢复决策链，
  以及失败信息格式化工具供 SupervisorAgent 进行总结。

恢复链（Recovery Chain）：retry → reassign → sub-decompose → escalate
- retry（重试）: 使用指数退避重新尝试
- reassign（重新分配）: 将任务分配给不同的 Specialist
- sub-decompose（子分解）: 将复杂任务拆分为更小的子任务
- escalate（升级）: 标记图为部分完成，由 Supervisor 尽力总结
- skip（跳过）: 跳过该任务继续执行
"""

from __future__ import annotations

from enum import Enum

from src.multi_agent.task import TaskNode, TaskResult, TaskStatus


class RecoveryAction(str, Enum):
    """故障恢复动作枚举 —— 定义当任务失败时可采取的行动。

    恢复链按顺序尝试：RETRY → REASSIGN → SUB_DECOMPOSE → ESCALATE
    每个步骤的尝试次数由 attempt 参数控制。
    """
    RETRY = "retry"               # 重试：使用指数退避重新执行该任务
    REASSIGN = "reassign"         # 重新分配：将任务分配给不同类型的 Specialist
    SUB_DECOMPOSE = "sub_decompose"  # 子分解：将复杂任务进一步拆分为更小的子任务
    ESCALATE = "escalate"         # 升级：标记图为部分完成，由 Supervisor 尽力总结
    SKIP = "skip"                 # 跳过：放弃该任务继续执行后续


def decide_recovery(
    task: TaskNode,
    result: TaskResult,
    attempt: int,
    max_retries: int = 2,  # 默认每个阶段最多尝试 2 次
) -> RecoveryAction:
    """根据失败上下文决定下一步恢复动作。

    决策策略（递增的恢复力度）：
    1. 前 max_retries 次失败 → RETRY（重试）
    2. 第 max_retries 次失败后 → REASSIGN（换专家试试）
    3. 第 max_retries + 1 次失败后 → SUB_DECOMPOSE（拆成更小任务）或 SKIP
    4. 所有方案穷尽 → ESCALATE（交给 Supervisor 处理）

    参数：
        task:        失败的任务节点
        result:      失败的任务结果（包含错误信息）
        attempt:     当前尝试次数（从 0 开始计数）
        max_retries: 每个恢复阶段的最大重试次数，默认 2

    返回：
        推荐的恢复动作
    """
    # 步骤 1：前几次失败 → 直接重试（简单问题可能通过重试解决）
    if attempt < max_retries:
        return RecoveryAction.RETRY

    # 步骤 2：重试耗尽 → 尝试分配给另一个 Specialist
    # （可能当前专家不适合该任务类型）
    if attempt == max_retries:
        return RecoveryAction.REASSIGN

    # 步骤 3：更换专家后仍失败 → 尝试将任务拆分为更小的子任务
    if attempt == max_retries + 1:
        # 只对足够复杂的任务尝试分解（描述长度 > 50 字符）
        # 简单任务分解意义不大，直接跳过
        if len(task.description) > 50:
            return RecoveryAction.SUB_DECOMPOSE
        return RecoveryAction.SKIP  # 简单任务 → 跳过

    # 步骤 4：所有恢复手段都用尽 → 升级到 Supervisor
    return RecoveryAction.ESCALATE


def format_error_for_supervisor(
    failed_tasks: list[tuple[TaskNode, TaskResult]],
) -> str:
    """格式化失败任务信息，供 SupervisorAgent 进行总结。

    将失败任务的详细信息整理为结构化报告，帮助 Supervisor
    理解哪些部分未能完成，以及原因是什么。

    参数：
        failed_tasks: (task, result) 元组列表，包含所有失败的任务及结果

    返回：
        格式化的失败摘要字符串，供 SupervisorAgent 用作综合上下文
    """
    lines = ["The following tasks failed despite recovery attempts:\n"]

    # 遍历每个失败任务，提取关键信息
    for task, result in failed_tasks:
        lines.append(f"  [{task.id}] {task.description}")
        lines.append(f"      Assigned to: {task.assigned_agent}")  # 分配的专家
        lines.append(f"      Error: {result.error}")  # 错误原因
        lines.append("")  # 空行分隔

    # 结尾提示：请 Supervisor 基于可用结果尽力总结
    lines.append("Please synthesize a best-effort response using available results.")
    return "\n".join(lines)