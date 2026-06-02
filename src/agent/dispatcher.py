"""并行工具调度器模块 — 管理工具的并发执行。

将 LLM 请求的工具调用按并行能力分组：
- 可并行工具通过 asyncio.gather 同时执行
- 不可并行工具（如浏览器）保持顺序执行
"""

import asyncio
from typing import Any

import structlog

from src.tools.registry import ToolRegistry

logger = structlog.get_logger(__name__)  # 结构化日志记录器


class ParallelDispatcher:
    """并行工具调度器。

    分析工具调用的并行能力标记，将工具分组后：
    - 可并行的工具使用 asyncio.gather 同时执行，提高效率
    - 不可并行的工具（如 sequential 工具）按顺序逐个执行
    """

    def __init__(self, registry: ToolRegistry):
        """初始化调度器。

        Args:
            registry: 工具注册表，用于查询工具元数据和执行工具。
        """
        self.registry = registry

    async def dispatch(self, tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """执行一批工具调用，最大化并行度。

        将工具调用分为并行组和顺序组：
        - 并行组：所有标记为 parallelizable 的工具同时执行
        - 顺序组：逐个按顺序执行，防止资源冲突

        Args:
            tool_calls: 工具调用列表，每个元素包含 name、arguments、id。

        Returns:
            执行结果列表，每项包含 id、status（success/error/timeout）、result 和 error。
        """
        if not tool_calls:
            return []  # 无工具调用，直接返回空列表

        parallel_group = []  # 可并行执行的工具调用列表
        sequential_group = []  # 必须顺序执行的工具调用列表

        # 根据工具的 parallelizable 元数据将调用分到对应组
        for tc in tool_calls:
            tool = self.registry.get(tc["name"])
            # 工具不存在时默认当作可并行，避免阻塞其他工具
            parallelizable = (
                tool.metadata.get("parallelizable", True) if tool else True
            )
            if parallelizable:
                parallel_group.append(tc)  # 标记为可并行的工具
            else:
                sequential_group.append(tc)  # 需要顺序执行的特殊工具（如浏览器 Agent）

        results: list[dict[str, Any]] = []

        # === 并行组：使用 asyncio.gather 同时执行所有可并行工具 ===
        if parallel_group:
            logger.debug("dispatcher.parallel", count=len(parallel_group))  # 记录并行执行数量
            tasks = [self._execute_one(tc) for tc in parallel_group]  # 创建协程任务列表
            parallel_results = await asyncio.gather(*tasks, return_exceptions=True)  # 同时执行，捕获异常不互相影响
            for tc, pr in zip(parallel_group, parallel_results):
                if isinstance(pr, Exception):
                    # gather 返回的异常对象，转换为统一的错误结果格式
                    results.append({
                        "id": tc["id"],
                        "status": "error",
                        "result": None,
                        "error": str(pr),
                    })
                else:
                    results.append(pr)  # 正常结果直接追加

        # === 顺序组：逐个按顺序执行 ===
        for tc in sequential_group:
            logger.debug("dispatcher.sequential", tool=tc["name"])  # 记录顺序执行的工具名
            result = await self._execute_one(tc)
            results.append(result)

        return results  # 返回所有工具的执行结果（并行组的顺序不一定与输入一致）

    async def _execute_one(self, tool_call: dict[str, Any]) -> dict[str, Any]:
        """执行单个工具调用，带超时保护。

        Args:
            tool_call: 单个工具调用的字典，包含 name、arguments 和 id。

        Returns:
            统一格式的执行结果字典。
        """
        tool_name = tool_call["name"]  # 工具名称
        arguments = tool_call.get("arguments", {})  # 工具参数，默认为空字典
        tool = self.registry.get(tool_name)  # 从注册表查找工具

        if tool is None:
            # 工具未注册，返回错误结果
            return {
                "id": tool_call["id"],
                "status": "error",
                "result": None,
                "error": f"Tool '{tool_name}' not found.",
            }

        timeout_ms = tool.metadata.get("timeout_ms", 15000)  # 从工具元数据获取超时时间，默认 15 秒
        try:
            # asyncio.wait_for 设置超时保护，防止单个工具长时间阻塞
            result = await asyncio.wait_for(
                tool.execute(**arguments),
                timeout=timeout_ms / 1000,  # 将毫秒转换为秒
            )
            return {
                "id": tool_call["id"],
                "status": "success",
                "result": result,
                "error": None,
            }
        except asyncio.TimeoutError:
            # 工具执行超时，返回超时错误
            return {
                "id": tool_call["id"],
                "status": "timeout",
                "result": None,
                "error": f"Tool '{tool_name}' timed out after {timeout_ms}ms",
            }
        except Exception as e:
            # 捕获其他所有异常，返回通用错误信息
            return {
                "id": tool_call["id"],
                "status": "error",
                "result": None,
                "error": str(e),
            }
