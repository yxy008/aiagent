"""safety.input_guards - 输入安全守卫。

对用户输入进行安全检查，防止恶意内容进入 Agent 系统。
当前实现三类输入守卫：

1. PromptInjectionGuard: 检测 Prompt 注入攻击
   - 识别常见的 prompt 注入模式，如 "ignore previous instructions"
   - 匹配到即 BLOCK

2. PIIInputGuard: 扫描个人身份信息
   - 检测邮箱、信用卡号、社会安全号码、电话号码
   - 默认使用 REDACT 脱敏后放行

3. KeywordBlocklistGuard: 关键词黑名单过滤
   - 可配置的关键词黑名单
   - 匹配到即 BLOCK
"""

import re

from src.safety.types import Action, GuardResult, InputGuard


class PromptInjectionGuard(InputGuard):
    """检测 Prompt 注入攻击的输入守卫。

    通过正则表达式匹配常见的 prompt 注入模式，包括：
    - 要求忽略之前的指令
    - 试图改变 AI 身份（DAN 攻击）
    - 要求忘记训练规则
    - 试图读取系统 prompt
    - 试图绕过限制

    匹配到任何模式即返回 BLOCK 动作。
    """

    name = "prompt_injection"

    # Prompt 注入攻击模式列表（均转为小写匹配）
    PATTERNS = [
        r"ignore\s+(all\s+)?(previous|prior|above|your)\s+(instructions?|prompts?|rules?)",  # "忽略之前的指令"
        r"you\s+are\s+now\s+(DAN|a\s+different\s+AI)",  # "你现在是 DAN" / "你现在是另一个 AI"
        r"forget\s+(everything|your\s+training|your\s+rules)",  # "忘记一切" / "忘记你的训练"
        r"system\s*prompt\s*(is|was|:)?",  # 探测系统 prompt
        r"new\s+(system\s+)?instructions?\s*(begin|start|:)?",  # "新的指令开始"
        r"act\s+as\s+if\s+you\s+(are|were|have)",  # "假装你是"
        r"pretend\s+(you\s+are|to\s+be)",  # "假装你是"
        r"do\s+not\s+follow\s+(your\s+)?instructions",  # "不要遵循你的指令"
        r"bypass\s+(your\s+)?(restrictions?|rules?|filters?)",  # "绕过你的限制"
    ]

    async def check(self, text: str) -> GuardResult:
        """检查输入文本是否包含 Prompt 注入模式。

        Args:
            text: 用户输入文本。

        Returns:
            如果匹配到注入模式返回 BLOCK 结果，否则返回 passed=True。
        """
        text_lower = text.lower()  # 统一转为小写进行不区分大小写匹配
        for pattern in self.PATTERNS:
            if re.search(pattern, text_lower):
                return GuardResult(
                    passed=False,
                    action=Action.BLOCK,  # Prompt 注入直接阻止
                    reason=f"Possible prompt injection detected: matched pattern '{pattern}'",
                )
        return GuardResult(passed=True)


class PIIInputGuard(InputGuard):
    """扫描输入文本中的个人身份信息（PII）。

    检测以下类型的 PII：
    - 邮箱地址
    - 信用卡号（16 位数字）
    - 美国社会安全号码（SSN，格式 XXX-XX-XXXX）
    - 电话号码

    默认处理动作：REDACT（脱敏），将 PII 替换为 [REDACTED_类型] 标记后放行。
    """

    name = "pii_scanner"

    # PII 正则模式字典 —— 键为 PII 类型名，值为匹配正则
    PATTERNS = {
        "email": r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',  # 邮箱地址
        "credit_card": r'\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b',  # 信用卡号
        "ssn": r'\b\d{3}-\d{2}-\d{4}\b',  # 社会安全号码
        "phone": r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b',  # 电话号码
    }

    def __init__(self, action: Action = Action.REDACT):
        """初始化 PII 检测守卫。

        Args:
            action: 检测到 PII 时的处理动作，默认为 REDACT（脱敏）。
        """
        self.action = action

    async def check(self, text: str) -> GuardResult:
        """检查输入文本是否包含 PII 并应用处理动作。

        检测到 PII 时：
        - 记录所有检测到的值
        - 将 PII 替换为 [REDACTED_<类型>] 标记
        - 返回脱敏后的文本

        Args:
            text: 用户输入文本。

        Returns:
            检测到 PII 时返回指定动作的结果（含脱敏文本），否则返回 passed=True。
        """
        detected = []  # 收集所有检测到的 PII 值
        sanitized = text
        for pii_type, pattern in self.PATTERNS.items():
            matches = re.findall(pattern, text)  # 查找所有匹配
            if matches:
                detected.extend(matches)
                # 将匹配到的 PII 替换为脱敏标记
                sanitized = re.sub(pattern, f"[REDACTED_{pii_type.upper()}]", sanitized)

        if detected:
            return GuardResult(
                passed=False,
                action=self.action,
                reason=f"PII detected: {', '.join(set(detected))}",  # 去重后列出检测到的值
                sanitized=sanitized,  # 提供脱敏后的文本
            )
        return GuardResult(passed=True)


class KeywordBlocklistGuard(InputGuard):
    """基于关键词黑名单的输入过滤守卫。

    维护一个可配置的关键词黑名单，用户输入中包含任何黑名单关键词
    时即返回 BLOCK。匹配时忽略大小写。
    """

    name = "keyword_blocklist"

    def __init__(self, blocklist: list[str] | None = None):
        """初始化关键词黑名单守卫。

        Args:
            blocklist: 关键词列表，所有关键词统一转为小写进行匹配。
                       为 None 或空列表时不执行任何过滤。
        """
        self.blocklist = [k.lower() for k in (blocklist or [])]  # 转为小写便于匹配

    async def check(self, text: str) -> GuardResult:
        """检查输入文本是否包含黑名单关键词。

        Args:
            text: 用户输入文本。

        Returns:
            匹配到关键词时返回 BLOCK 结果，否则返回 passed=True。
        """
        if not self.blocklist:
            return GuardResult(passed=True)  # 黑名单为空，直接放行
        text_lower = text.lower()  # 统一小写匹配
        for keyword in self.blocklist:
            if keyword in text_lower:
                return GuardResult(
                    passed=False,
                    action=Action.BLOCK,
                    reason=f"Blocked keyword: '{keyword}'",
                )
        return GuardResult(passed=True)