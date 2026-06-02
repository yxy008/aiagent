"""对话摘要器 — 压缩旧消息以保持在上下文窗口限制内。

当消息历史超过 token 阈值时，将较旧的消息压缩为简明摘要，
同时保留语义连续性，确保后续对话能够理解之前的上下文。
"""

from typing import Any

import structlog

logger = structlog.get_logger(__name__)  # 结构化日志记录器


class ConversationSummarizer:
    """会话历史摘要器，用于管理上下文窗口压力。

    当消息历史过长超过 token 限制时，将旧的对话内容压缩为简洁摘要，
    帮助 Agent 在有限的上下文窗口中仍能保持对先前对话的理解。
    """

    def __init__(self, llm_provider=None, model: str = "gpt-4o-mini"):
        """初始化摘要器。

        参数:
            llm_provider: LLM 提供商实例，用于生成高质量摘要。
                          如果为 None，则使用简单的抽取式摘要。
            model: 用于摘要生成的模型名称，默认使用轻量级模型 "gpt-4o-mini"
                   以降低摘要生成成本。
        """
        self.llm = llm_provider  # LLM 提供商（可选）
        self.model = model  # 摘要模型名称

    async def summarize(self, messages: list[dict[str, Any]]) -> str:
        """将消息列表摘要为一到两段简明文字。

        如果配置了 LLM 提供商，使用 LLM 生成摘要；
        否则回退到简单抽取式摘要（取首条用户问题和最后助手回复）。

        参数:
            messages: 需要摘要的消息列表（dict 格式，包含 role、content 等字段）

        返回:
            摘要文本字符串。
        """
        if self.llm:
            return await self._llm_summarize(messages)  # 使用 LLM 生成摘要
        return self._extractive_summarize(messages)  # 回退到抽取式摘要

    async def _llm_summarize(self, messages: list[dict[str, Any]]) -> str:
        """使用轻量级 LLM 生成对话摘要。

        将消息拼接为对话文本，发送给 LLM 进行摘要。

        参数:
            messages: 需要摘要的消息列表

        返回:
            LLM 生成的摘要文本。
        """
        # 拼接对话文本，每条消息截取前 500 字符避免过长
        conversation = "\n".join(
            f"{m['role']}: {str(m.get('content', ''))[:500]}"
            for m in messages
        )

        # 摘要提示词：要求 LLM 关注用户问题和关键信息交换
        prompt = (
            "Summarize this conversation in 2-3 sentences. Focus on the user's questions "
            "and the key information exchanged. Be concise.\n\n"
            f"Conversation:\n{conversation}\n\nSummary:"
        )

        try:
            response = await self.llm.chat(
                [{"role": "user", "content": prompt}],
                model=self.model,
                max_tokens=200,  # 限制摘要长度在 200 token 以内
            )
            return response.content or "Previous conversation summarized."
        except Exception as e:
            # LLM 摘要失败时记录警告并回退到抽取式摘要
            logger.warning("summarizer.llm_failed", error=str(e))
            return self._extractive_summarize(messages)

    def _extractive_summarize(self, messages: list[dict[str, Any]]) -> str:
        """简单抽取式摘要 — 提取首条用户问题和最后助手回复。

        这是在无 LLM 或 LLM 调用失败时的降级方案，通过提取关键消息
        提供基本的上下文连续性。

        参数:
            messages: 需要摘要的消息列表

        返回:
            抽取的关键片段组成的摘要文本。
        """
        if not messages:
            return ""  # 空消息列表返回空摘要

        parts = []
        # 提取第一条用户消息（问题）
        for m in messages:
            if m["role"] == "user" and m.get("content"):
                parts.append(f"User asked: {str(m['content'])[:200]}")  # 截取前 200 字符
                break

        # 提取最后一条助手回复（答案）
        for m in reversed(messages):  # 从后向前遍历获取最近的回复
            if m["role"] == "assistant" and m.get("content"):
                parts.append(f"Previous answer: {str(m['content'])[:200]}")
                break

        return " | ".join(parts) if parts else "Previous conversation."  # 用竖线连接各片段