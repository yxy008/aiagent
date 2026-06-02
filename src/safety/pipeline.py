"""safety.pipeline - 安全守卫管道。

GuardPipeline 将输入和输出安全守卫组织成可配置的检查链。
每个守卫可以独立配置处理动作（block/warn/redact/log_only），
管道按顺序执行守卫，并根据结果决定是否阻断流程。

核心设计原则：
- 输入检查：按序执行，遇到 BLOCK 即返回，REDACT 会修改内容后继续
- 输出检查：按序执行，遇到 BLOCK 即返回
- 守卫失败时记录结构化日志便于审计
"""

from dataclasses import dataclass, field

import structlog

from src.safety.types import Action, GuardResult, InputGuard, OutputGuard

logger = structlog.get_logger(__name__)


@dataclass
class GuardPipeline:
    """安全守卫检查管道 —— 整合输入和输出守卫。

    使用时：
    1. 创建 GuardPipeline 实例
    2. 通过 input_guards 和 output_guards 添加守卫
    3. 调用 check_input() / check_output() 执行检查

    Attributes:
        input_guards: 输入守卫列表，按列表顺序执行。
        output_guards: 输出守卫列表，按列表顺序执行。
    """

    input_guards: list[InputGuard] = field(default_factory=list)
    output_guards: list[OutputGuard] = field(default_factory=list)

    async def check_input(self, text: str) -> GuardResult:
        """对用户输入执行所有输入安全检查。

        检查流程：
        1. 按序执行 input_guards 列表中的每个守卫
        2. 若守卫返回 BLOCK → 立即返回该结果，不再继续检查
        3. 若守卫返回 REDACT 且提供了 sanitized 内容 → 更新 text，继续后续检查
        4. 若所有守卫通过 → 返回 passed=True 的结果

        Args:
            text: 用户输入的原始文本。

        Returns:
            第一个阻塞结果、或最后一个非通过结果、或通过结果。
        """
        for guard in self.input_guards:
            result = await guard.check(text)
            if not result.passed:
                logger.warning(
                    "input_guard.blocked",
                    guard=guard.name,
                    reason=result.reason,
                )
                if result.action == Action.BLOCK:
                    return result  # BLOCK 动作：立即返回，阻断流程
                if result.action == Action.REDACT and result.sanitized:
                    text = result.sanitized  # REDACT 动作：使用脱敏后的文本继续检查
        return GuardResult(passed=True, action=Action.LOG_ONLY)

    async def check_output(self, text: str) -> GuardResult:
        """对 Agent 输出执行所有输出安全检查。

        检查流程：
        1. 按序执行 output_guards 列表中的每个守卫
        2. 若守卫返回 BLOCK → 立即返回该结果

        Args:
            text: Agent 生成的响应文本。

        Returns:
            第一个阻塞结果、或通过结果。
        """
        for guard in self.output_guards:
            result = await guard.check(text)
            if not result.passed:
                logger.warning(
                    "output_guard.blocked",
                    guard=guard.name,
                    reason=result.reason,
                )
                if result.action == Action.BLOCK:
                    return result  # BLOCK 动作：立即返回，阻止响应发送给用户
        return GuardResult(passed=True, action=Action.LOG_ONLY)