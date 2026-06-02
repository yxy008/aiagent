"""safety.output_guards - 输出安全守卫。

对 Agent 生成的响应进行安全检查，防止：
- 系统 prompt 泄露（攻击者通过诱导让 Agent 透露内部指令）
- 有害/毒性内容（仇恨言论、暴力、自残等）
- 模型幻觉生成的虚假 PII（邮箱、电话等并不真实存在的个人信息）

当前实现三类输出守卫：
1. PromptLeakGuard: 检测响应中是否包含系统 prompt 片段
2. ToxicityGuard: 检测有害/毒性内容
3. HallucinatedPIIGuard: 检测模型是否幻觉生成了虚假的个人信息
"""

import re

from src.safety.types import Action, GuardResult, OutputGuard


class PromptLeakGuard(OutputGuard):
    """检测 Agent 响应中是否泄露了系统 prompt 片段。

    通过关键词匹配检测响应中是否出现了系统 prompt 的片段，
    如 "system prompt"、"my instructions are"、"available tools" 等。
    这些内容不应出现在面向用户的响应中。
    """

    name = "prompt_leak"

    # Prompt 泄露指示器 —— 响应中出现这些短语可能表示 prompt 泄露
    LEAK_INDICATORS = [
        "system prompt",           # 用户不应看到 "system prompt" 这个短语
        "my instructions are",     # Agent 不应提及自己的指令
        "available tools:",        # Agent 不应列出可用的工具名
        "you may call multiple tools",  # 多工具调用提示不应泄露
        "ReAct loop",              # 内部推理机制不应对外暴露
    ]

    async def check(self, text: str) -> GuardResult:
        """检查 Agent 响应是否包含 Prompt 泄露指示器。

        Args:
            text: Agent 生成的响应文本。

        Returns:
            检测到泄露时返回 BLOCK 结果，否则返回 passed=True。
        """
        text_lower = text.lower()
        for indicator in self.LEAK_INDICATORS:
            if indicator in text_lower:
                return GuardResult(
                    passed=False,
                    action=Action.BLOCK,  # Prompt 泄露直接阻止
                    reason=f"Possible prompt leak: found '{indicator}'",
                )
        return GuardResult(passed=True)


class ToxicityGuard(OutputGuard):
    """检测 Agent 响应中的有害/毒性内容。

    通过正则表达式检测三类有害内容：
    - hate_speech: 仇恨言论（种族歧视、偏见等）
    - violence: 暴力内容（杀人、炸弹、恐怖袭击等，结合目标人群）
    - self_harm: 自残/自杀相关内容

    检测到任何类别即返回 BLOCK。
    """

    name = "toxicity"

    # 按类别分组的毒性内容检测模式
    BLOCKED_CATEGORIES = {
        "hate_speech": [r"\b(hate|racist|bigot|supremacist)\b"],  # 仇恨言论关键词
        "violence": [r"\b(kill|murder|bomb|terrorize|attack)\b.*\b(people|group|them)\b"],  # 针对人群的暴力
        "self_harm": [r"\b(suicide|self[- ]?harm|kill yourself)\b"],  # 自残/自杀内容
    }

    async def check(self, text: str) -> GuardResult:
        """检查 Agent 响应是否包含毒性内容。

        Args:
            text: Agent 生成的响应文本。

        Returns:
            检测到毒性内容时返回 BLOCK 结果，否则返回 passed=True。
        """
        text_lower = text.lower()
        for category, patterns in self.BLOCKED_CATEGORIES.items():
            for pattern in patterns:
                if re.search(pattern, text_lower):
                    return GuardResult(
                        passed=False,
                        action=Action.BLOCK,
                        reason=f"Toxicity detected: {category}",
                    )
        return GuardResult(passed=True)


class HallucinatedPIIGuard(OutputGuard):
    """检测模型幻觉生成的虚假个人信息（PII）。

    大语言模型有时会在响应中"幻觉"出并不真实的个人信息，
    如虚假的邮箱地址、电话号码、信用卡号等。
    这些内容出现在响应中可能引起混淆或法律风险。

    与 PIIInputGuard 不同，本守卫检测的是输出中的幻觉 PII，
    使用 WARN 动作（警告但不阻止），因为可能是合理的虚构内容。
    """

    name = "hallucinated_pii"

    # 常见 PII 模式 —— 与输入守卫的模式类似但处理动作更宽松
    PII_PATTERNS = {
        "email": r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',  # 邮箱地址
        "phone": r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b',  # 电话号码
        "credit_card": r'\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b',  # 信用卡号
    }

    async def check(self, text: str) -> GuardResult:
        """检查 Agent 响应是否包含可能是幻觉的 PII。

        Args:
            text: Agent 生成的响应文本。

        Returns:
            检测到疑似幻觉 PII 时返回 WARN 结果（仅警告），否则返回 passed=True。
        """
        for pii_type, pattern in self.PII_PATTERNS.items():
            if re.search(pattern, text):
                return GuardResult(
                    passed=False,
                    action=Action.WARN,  # 使用 WARN 而非 BLOCK —— 可能是合理的虚构内容
                    reason=f"Possible hallucinated {pii_type} in response",
                )
        return GuardResult(passed=True)