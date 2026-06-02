"""observability.cost_tracker - LLM 调用成本追踪器。

本模块提供线程安全的 Token 消耗与费用追踪功能。根据已发布的模型定价
（每百万 Token 的美元价格），自动计算每个会话的累计费用。

主要功能：
- 按会话跟踪 Token 消耗（input/output）
- 自动按模型定价计算费用（USD）
- 支持预算限制检查
- 提供全局聚合统计
"""

import threading
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

# 模型定价表 —— 单位：美元/百万 Token（输入和输出价格通常不同）
# 这些价格是近似值，生产环境应定期从 API 定价页更新
MODEL_PRICING: dict[str, dict[str, float]] = {
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4-turbo": {"input": 10.00, "output": 30.00},
    "claude-opus-4-7": {"input": 15.00, "output": 75.00},
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
    "claude-haiku-4-5-20251001": {"input": 0.80, "output": 4.00},
}


class CostTracker:
    """线程安全的 Token 消耗与费用追踪器。

    按 session_id 分别追踪每个会话的 Token 消耗和费用。
    所有写操作使用 threading.Lock 保证线程安全。

    Attributes:
        budget_limit_usd: 可选的会话预算上限（美元），超过后 is_budget_exceeded() 返回 True。
    """

    def __init__(self, budget_limit_usd: float | None = None):
        self._lock = threading.Lock()  # 线程锁，保护共享字典的并发写入
        self._session_costs: dict[str, float] = {}  # session_id → 累计费用（美元）
        self._session_tokens: dict[str, dict[str, int]] = {}  # session_id → {"input": N, "output": M}
        self.budget_limit_usd = budget_limit_usd  # 可选预算上限

    def add_usage(
        self,
        session_id: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
    ) -> float:
        """记录一次 LLM 调用的 Token 使用量，返回本次调用费用。

        费用计算公式：
            cost = (input_tokens / 1,000,000) * input_price + (output_tokens / 1,000,000) * output_price

        Args:
            session_id: 会话 ID，用于按会话聚合。
            model: 使用的 LLM 模型名称（必须在 MODEL_PRICING 中存在）。
            input_tokens: 输入（prompt）Token 数。
            output_tokens: 输出（completion）Token 数。

        Returns:
            本次调用的估算费用（美元）。
        """
        pricing = MODEL_PRICING.get(model, {"input": 0.0, "output": 0.0})  # 未找到定价时按零费用
        cost = (
            (input_tokens / 1_000_000) * pricing["input"]
            + (output_tokens / 1_000_000) * pricing["output"]
        )

        with self._lock:
            # 累加会话费用
            self._session_costs[session_id] = (
                self._session_costs.get(session_id, 0.0) + cost
            )
            # 累加会话 Token 数
            if session_id not in self._session_tokens:
                self._session_tokens[session_id] = {"input": 0, "output": 0}
            self._session_tokens[session_id]["input"] += input_tokens
            self._session_tokens[session_id]["output"] += output_tokens

        logger.debug(
            "cost_tracker.usage",
            session_id=session_id,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
        )

        return cost

    def get_session_cost(self, session_id: str) -> float:
        """获取指定会话的累计费用。

        Args:
            session_id: 会话 ID。

        Returns:
            累计费用（美元），会话不存在时返回 0.0。
        """
        with self._lock:
            return self._session_costs.get(session_id, 0.0)

    def get_session_tokens(self, session_id: str) -> dict[str, int]:
        """获取指定会话的 Token 消耗统计。

        Args:
            session_id: 会话 ID。

        Returns:
            如 {"input": 1500, "output": 800}，会话不存在时返回零值。
        """
        with self._lock:
            return self._session_tokens.get(session_id, {"input": 0, "output": 0})

    def is_budget_exceeded(self, session_id: str) -> bool:
        """检查指定会话是否已超出预算上限。

        Args:
            session_id: 会话 ID。

        Returns:
            如果设置了预算上限且会话费用超限则返回 True，否则返回 False。
        """
        if self.budget_limit_usd is None:
            return False  # 未设置预算，永不超过
        return self.get_session_cost(session_id) >= self.budget_limit_usd

    def reset_session(self, session_id: str) -> None:
        """重置指定会话的费用和 Token 计数。

        Args:
            session_id: 要重置的会话 ID。
        """
        with self._lock:
            self._session_costs.pop(session_id, None)  # 安全删除，不存在也不报错
            self._session_tokens.pop(session_id, None)

    def get_total_stats(self) -> dict[str, Any]:
        """获取所有会话的聚合统计信息。

        Returns:
            包含以下字段的字典：
            - total_cost_usd: 总费用（美元，保留 6 位小数）
            - total_sessions: 总会话数
            - total_input_tokens: 总输入 Token 数
            - total_output_tokens: 总输出 Token 数
        """
        with self._lock:
            total_cost = sum(self._session_costs.values())
            total_sessions = len(self._session_costs)
            total_input = sum(t.get("input", 0) for t in self._session_tokens.values())
            total_output = sum(t.get("output", 0) for t in self._session_tokens.values())
        return {
            "total_cost_usd": round(total_cost, 6),
            "total_sessions": total_sessions,
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
        }


# 模块级全局单例 —— 应用启动时自动创建
_cost_tracker = CostTracker()


def get_cost_tracker() -> CostTracker:
    """获取全局 CostTracker 单例实例。

    Returns:
        模块级全局 CostTracker 实例。
    """
    return _cost_tracker