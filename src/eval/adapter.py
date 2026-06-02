"""eval.adapter - 评估框架适配器。

为 Agent 提供多种评估后端的统一集成适配器，当前支持：

1. deepeval 评估框架适配
   - 答案相关性和忠实度指标评估
   - 需要 pip install deepeval

本适配器将 Agent 的运行时轨迹转换为评估框架期望的格式。
"""

from __future__ import annotations

import time
from typing import Any, Callable

import structlog

logger = structlog.get_logger(__name__)


class EvalAdapter:
    """将 Agent 执行轨迹适配为评估框架期望的格式。

    封装 Agent 的 invoke/run，将每次执行转换为评估框架可消费的记录，
    收集延迟、成功/失败、输出文本等关键指标。

    Attributes:
        agent_run_fn: Agent 的执行函数签名 (input: str) -> AgentResult。
        agent_name: Agent 注册名称。
        model: 使用的 LLM 模型名称。
    """

    def __init__(self, agent_run_fn: Callable[..., Any], agent_name: str = "", model: str = ""):
        self.agent_run_fn = agent_run_fn  # Agent 执行函数
        self.agent_name = agent_name  # Agent 名称
        self.model = model            # 模型名称

    def collect(
        self,
        inputs: list[str],
        expected_outputs: list[str] | None = None,
        contexts: list[list[str]] | None = None,
    ) -> list[dict[str, Any]]:
        """对输入列表执行 Agent 并收集评估格式的结果。

        每条结果记录包含：
        - input: 原始输入文本
        - actual_output: Agent 实际输出
        - expected_output: 期望输出（如果提供）
        - retrieval_context: 检索到的上下文（如果提供）
        - success: Agent 是否成功执行
        - latency_ms: 执行延迟（毫秒）
        - error: 错误信息（如果失败）

        Args:
            inputs: 输入文本列表。
            expected_outputs: 期望输出列表（与 inputs 一一对应）。
            contexts: 检索上下文列表（与 inputs 一一对应）。

        Returns:
            评估结果记录列表。
        """
        results: list[dict[str, Any]] = []
        for i, user_input in enumerate(inputs):
            t0 = time.perf_counter()  # 高精度计时器起点
            try:
                response = self.agent_run_fn(user_input)  # 调用 Agent 执行
                # 尝试提取文本输出 —— 响应可能是字符串、对象或字典
                if isinstance(response, str):
                    output = response
                elif hasattr(response, "final_answer"):
                    output = response.final_answer  # AgentResult 对象
                elif isinstance(response, dict):
                    output = response.get("final_answer", str(response))  # 字典格式
                else:
                    output = str(response)
                success = True
                error = None
            except Exception as e:
                output = ""
                success = False
                error = str(e)

            latency = (time.perf_counter() - t0) * 1000  # 计算延迟（毫秒）

            # 构建评估记录
            results.append({
                "input": user_input,
                "actual_output": output,
                "expected_output": expected_outputs[i] if expected_outputs else "",
                "retrieval_context": contexts[i] if contexts else [],
                "success": success,
                "latency_ms": round(latency, 2),
                "error": error,
            })

        return results

    def to_deepeval_test_cases(
        self,
        inputs: list[str],
        expected_outputs: list[str],
        contexts: list[list[str]] | None = None,
    ) -> list[Any]:
        """构建 deepeval 评估框架的 LLMTestCase 列表。

        需要 pip install deepeval。
        deepeval LLMTestCase 包含：
        - input: 用户输入
        - actual_output: Agent 实际输出
        - expected_output: 期望输出
        - context: 检索到的上下文（用于忠实度/factual consistency 评估）

        Args:
            inputs: 用户输入列表。
            expected_outputs: 期望输出列表。
            contexts: 上下文列表（可选）。

        Returns:
            deepeval LLMTestCase 对象列表。
        """
        try:
            from deepeval.test_case import LLMTestCase  # 延迟导入避免硬依赖
        except ImportError:
            raise ImportError("deepeval is required. Install: pip install deepeval")

        # 收集 Agent 执行结果
        results = self.collect(inputs, expected_outputs, contexts)
        # 转换为 deepeval LLMTestCase
        return [
            LLMTestCase(
                input=r["input"],
                actual_output=r["actual_output"],
                expected_output=r["expected_output"],
                context=r["retrieval_context"] if r["retrieval_context"] else None,
            )
            for r in results
        ]

    def compute_benchmark_metrics(self, inputs: list[str]) -> dict[str, float]:
        """在输入集上计算基准指标。

        所有输入各运行一次，返回聚合统计。

        Returns:
            包含以下字段的字典：
            - success_rate: 成功率（0.0 ~ 1.0）
            - avg_latency_ms: 平均延迟（毫秒）
            - total_calls: 总调用次数
            - failed_calls: 失败调用次数
        """
        results = self.collect(inputs)
        succeeded = sum(1 for r in results if r["success"])  # 成功计数
        total = len(results)
        avg_latency = (
            sum(r["latency_ms"] for r in results) / total if total > 0 else 0
        )
        return {
            "success_rate": succeeded / total if total > 0 else 0,
            "avg_latency_ms": round(avg_latency, 2),
            "total_calls": total,
            "failed_calls": total - succeeded,
        }


# 便捷函数：创建评估适配器并运行基准测试
def quick_benchmark(
    agent_fn: Callable[..., Any],
    test_inputs: list[str],
    agent_name: str = "",
    model: str = "",
) -> dict[str, float]:
    """快速运行 Agent 基准测试。

    Args:
        agent_fn: Agent 执行函数。
        test_inputs: 测试输入列表。
        agent_name: Agent 名称。
        model: 模型名称。

    Returns:
        基准测试指标字典。
    """
    adapter = EvalAdapter(agent_fn, agent_name, model)
    return adapter.compute_benchmark_metrics(test_inputs)