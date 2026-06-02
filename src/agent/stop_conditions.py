"""ReAct 循环的终止条件检查模块。

在每次推理迭代开始前，检查是否满足停止条件，
防止无限循环和资源耗尽。
"""

from src.agent.state import AgentState


class StopChecker:
    """封装 ReAct 循环的所有终止条件检查逻辑。

    负责判断循环是否应该停止，支持以下三种终止条件：
    1. 达到最大迭代次数限制
    2. 超出循环超时时间
    3. 超出预算限制
    """

    def __init__(self, max_iterations: int = 10, loop_timeout_seconds: float = 120.0):
        """初始化停止检查器。

        Args:
            max_iterations: 单次用户请求允许的最大推理迭代次数，默认 10。
            loop_timeout_seconds: 单次循环的最大执行时间（秒），默认 120 秒。
        """
        self.max_iterations = max_iterations  # 最大迭代次数阈值
        self.loop_timeout_seconds = loop_timeout_seconds  # 循环超时时间（秒）

    def check(
        self,
        state: AgentState,
        elapsed_seconds: float,
        budget_exceeded: bool = False,
    ) -> str | None:
        """检查所有终止条件。

        按顺序检查：已完成 → 超过最大迭代 → 超过超时时间 → 预算超支。
        一旦某个条件触发，立即返回停止原因，不再检查后续条件。

        Args:
            state: 当前 Agent 状态，包含迭代次数和完成标记。
            elapsed_seconds: 从循环开始到现在经过的时间（秒）。
            budget_exceeded: 是否已超出费用预算。

        Returns:
            None 表示循环可以继续执行，否则返回停止原因的字符串描述。
        """
        if state.is_complete:
            return None  # 已经标记为完成，无需再停止

        if state.iteration_count >= self.max_iterations:
            # 迭代次数已达上限，强制停止防止无限循环
            return f"max_iterations ({self.max_iterations}) reached"

        if elapsed_seconds >= self.loop_timeout_seconds:
            # 循环耗时超过配置的超时时间
            return f"loop_timeout ({self.loop_timeout_seconds}s) exceeded"

        if budget_exceeded:
            # 费用预算已超出限制
            return "budget exceeded"

        return None  # 所有条件检查通过，可以继续循环

    def force_completion_reason(self, state: AgentState) -> str:
        """生成循环被强制终止时的可读原因描述。

        用于在最终回答中告知用户为何 Agent 的推理被中断。

        Args:
            state: 当前 Agent 状态。

        Returns:
            人类可读的终止原因字符串。
        """
        if state.iteration_count >= self.max_iterations:
            return f"Reached maximum of {self.max_iterations} reasoning iterations."
        # 如果不是迭代次数原因，则必然是超时
        return "The agent took too long to respond."
