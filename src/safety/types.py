"""safety.types - 安全模块共享类型定义。

本模块定义了安全守卫系统的核心数据类型，打破 safety 模块内部的循环导入。
定义了守卫检查的结果类型（GuardResult）、处理动作（Action）以及
输入守卫和输出守卫的基类。
"""

from dataclasses import dataclass
from enum import Enum


class Action(str, Enum):
    """安全守卫对不安全内容采取的处理动作。

    四种处理级别由轻到重：
    - LOG_ONLY: 仅记录日志，不阻止 —— 用于审计和监控
    - WARN: 发出警告但允许继续 —— 用于低风险场景
    - REDACT: 自动脱敏/替换敏感内容后放行 —— 用于 PII 检测等
    - BLOCK: 完全阻止内容传递 —— 用于明确的攻击/违规
    """
    BLOCK = "block"         # 阻止：不将内容传递给 LLM 或用户
    WARN = "warn"           # 警告：发出警告但放行
    REDACT = "redact"       # 脱敏：替换敏感内容后放行
    LOG_ONLY = "log_only"   # 仅记录：不做干预，仅记录日志


@dataclass
class GuardResult:
    """安全守卫检查的结果。

    Attributes:
        passed: 是否通过检查（True=安全，False=触发守卫）。
        action: 建议的处理动作（由守卫决定）。
        reason: 触发守卫的原因说明（用于日志和用户提示）。
        sanitized: 脱敏后的文本内容（仅当 action=REDACT 时有效）。
    """
    passed: bool
    action: Action = Action.BLOCK
    reason: str = ""
    sanitized: str | None = None  # 脱敏后的文本，仅 REDACT 动作时非空


class InputGuard:
    """输入安全守卫基类 —— 检查用户输入是否安全。

    子类需实现 check() 方法。常见实现：
    - PromptInjectionGuard: 检测 prompt 注入攻击
    - PIIInputGuard: 检测个人身份信息泄露
    - KeywordBlocklistGuard: 关键词黑名单过滤
    """

    name: str = "base_input_guard"  # 守卫名称 —— 子类应覆盖此属性

    async def check(self, text: str) -> GuardResult:
        """检查输入文本是否安全。

        Args:
            text: 用户输入文本。

        Returns:
            GuardResult 表示检查结果。

        Raises:
            NotImplementedError: 子类必须实现此方法。
        """
        raise NotImplementedError


class OutputGuard:
    """输出安全守卫基类 —— 检查 Agent 输出是否安全。

    子类需实现 check() 方法。常见实现：
    - PromptLeakGuard: 检测系统 prompt 泄露
    - ToxicityGuard: 检测有害/毒性内容
    - HallucinatedPIIGuard: 检测模型幻觉生成的虚假 PII
    """

    name: str = "base_output_guard"  # 守卫名称 —— 子类应覆盖此属性

    async def check(self, text: str) -> GuardResult:
        """检查输出文本是否安全。

        Args:
            text: Agent 输出文本。

        Returns:
            GuardResult 表示检查结果。

        Raises:
            NotImplementedError: 子类必须实现此方法。
        """
        raise NotImplementedError