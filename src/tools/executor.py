"""工具执行器模块 - 负责执行工具并处理超时、重试和错误。

ToolExecutor 是工具系统的执行引擎。它将工具调用包装上超时保护、
重试策略和错误归一化处理，确保任何工具执行失败都不会导致 Agent
整体崩溃。后续阶段还会通过此模块将高风险工具路由到沙箱管理器。
"""

import asyncio  # 用于 asyncio.wait_for 实现超时，asyncio.sleep 实现重试间隔
from typing import Any

import structlog  # 结构化日志库，便于日志聚合和搜索

from src.tools.base import ToolDefinition  # 执行器需要知道工具的定义（尤其是 metadata）

logger = structlog.get_logger(__name__)  # 创建模块级日志记录器


class ToolExecutor:
    """工具执行器，支持重试、超时和错误归一化。

    执行流程：
        1. 从工具的 metadata 中读取 max_retries（最大重试次数）和 timeout_ms（超时时间）
        2. 循环尝试执行（首次 + 重试次数），每次都设置超时保护
        3. 如果超时：记录警告日志，等待递增延迟后重试
        4. 如果其他异常：记录错误日志，等待递增延迟后重试
        5. 所有重试耗尽后，返回统一格式的错误结果

    后续阶段：还会通过 _sandbox_manager 将高风险工具路由到沙箱执行。
    """

    def __init__(self):
        """初始化工具执行器。"""
        # 沙箱管理器，后续阶段设置，目前为 None
        self._sandbox_manager = None

    async def execute(
        self,
        tool: ToolDefinition,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """执行工具并处理重试和超时。

        参数：
            tool: 要执行的工具定义
            arguments: 传递给工具处理器的关键字参数字典

        返回：
            {
                "status": "success"|"error"|"timeout",
                "result": 任意类型（成功时的结果）,
                "error": 字符串或 None（失败时的错误信息）
            }
        """
        # 从元数据中读取执行策略配置，带默认值兜底
        max_retries = tool.metadata.get("max_retries", 2)      # 默认最多重试 2 次
        timeout_ms = tool.metadata.get("timeout_ms", 15000)    # 默认超时 15 秒（15000毫秒）
        last_error = None  # 跟踪最后一次发生的错误信息

        # 循环尝试，包括首次执行（attempt=0）和重试（attempt=1,2,...）
        for attempt in range(max_retries + 1):
            try:
                # asyncio.wait_for 包装工具执行，设置超时上限
                # timeout 参数单位是秒，所以需要从毫秒转换
                result = await asyncio.wait_for(
                    tool.execute(**arguments),          # 调用工具处理器并传入所有参数
                    timeout=timeout_ms / 1000,          # 毫秒转秒
                )
                # 执行成功，返回统一格式的成功结果
                return {"status": "success", "result": result, "error": None}
            except asyncio.TimeoutError:
                # 超时异常分支：工具执行时间超过了 timeout_ms 设置的上限
                # 可能原因：API 响应慢、网络问题、计算量大
                last_error = f"Tool '{tool.name}' timed out after {timeout_ms}ms"
                logger.warning("tool_executor.timeout", tool=tool.name, attempt=attempt + 1)  # 记录超时警告
                if attempt < max_retries:
                    # 还有重试机会，等待递增时间后重试（第1次等1秒，第2次等2秒...）
                    await asyncio.sleep(1 * (attempt + 1))
            except Exception as e:
                # 通用异常分支：工具执行过程中抛出了其他异常
                # 可能原因：参数错误、API 返回错误、代码逻辑 bug
                last_error = str(e)
                logger.error("tool_executor.error", tool=tool.name, error=last_error)  # 记录错误日志
                if attempt < max_retries:
                    # 还有重试机会，等待递增时间后重试
                    await asyncio.sleep(1 * (attempt + 1))

        # 所有重试机会都已耗尽，返回统一格式的失败结果
        return {"status": "error", "result": None, "error": last_error}