"""eval.trace_reporter - AgentScope SDK 追踪上报模块。

将 Agent 的每次执行追踪数据上报到 AgentScope 评估平台。
支持：
- Spans 格式（每步一个 Span，含名称、开始/结束时间、属性）
- 会话的完整执行轨迹上报表
- Agent 发现注册表上报（工具集、模型配置等元数据）

AgentScope 是 Agent 评估与可观测性平台，通过此模块
将 Agent 的运行时数据发送到 AgentScope 进行可视化分析。

当 AGENTSCOPE_ENABLED 环境变量为 "true" 或 "1" 时启用追踪上报。
"""

from __future__ import annotations

import os
import uuid
import asyncio
import time
from datetime import datetime, timezone
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


_agentscope_enabled = os.getenv("AGENTSCOPE_ENABLED", "").lower() in ("1", "true")  # 环境变量判断是否启用


class AgentScopeReporter:
    """向 AgentScope 评估平台上报追踪数据的客户端。

    会话上报流程：
    1. start_session() → 标记会话开始
    2. 每步执行后调用 on_step_start() / on_step_end() 创建 Spans
    3. end_session() → 标记会话结束，聚合上报

    同时支持 Agent 发现注册表上报（report_agent_registry）。

    Attributes:
        enabled: 是否启用上报（取决于 AGENTSCOPE_ENABLED 环境变量）。
        endpoint: AgentScope API 基础 URL。
        _session_id: 当前会话 ID。
        _spans: 当前会话的 Span 列表。
        _start_time: 会话开始时间。
    """

    def __init__(self):
        self.enabled = _agentscope_enabled  # 是否实际启用上报
        # AgentScope API 端点 —— 默认本地开发地址
        self.endpoint = os.getenv("AGENTSCOPE_ENDPOINT", "http://localhost:8000/api/v1/traces")
        self._session_id = ""
        self._spans: list[dict[str, Any]] = []  # 当前会话的 Span 缓冲区
        self._start_time = 0.0  # 会话开始时间戳

    def _ensure_httpx(self):
        """确保 httpx 库可用 —— 延迟导入以避免硬依赖。

        Returns:
            httpx 模块。

        Raises:
            ImportError: httpx 未安装且 AgentScope 启用时抛出。
        """
        import httpx
        return httpx

    # ==================== 会话管理 ====================

    def start_session(self, session_id: str = "") -> str:
        """开始新的追踪会话 —— 创建新的 Trace ID。

        AgentScope 中每个会话对应一个 Trace，
        每个 Tool 调用或 LLM 调用对应 Trace 下的一个 Span。

        Args:
            session_id: 外部传入的会话 ID（不提供则自动生成 8 位 hex）。

        Returns:
            生成的会话 ID。
        """
        self._session_id = session_id or uuid.uuid4().hex[:8]  # 自动或使用传入的 ID
        self._spans = []  # 清空上一会话的 Span
        self._start_time = time.time()  # 记录开始时间
        return self._session_id

    def end_session(self) -> list[dict[str, Any]]:
        """结束当前追踪会话 —— 返回所有 Span 并准备上报。

        收集的 Spans 将在稍后通过 report_session() 异步发送到 AgentScope。

        Returns:
            当前会话所有 Span 的快照列表。
        """
        duration = time.time() - self._start_time  # 会话总时长（秒）
        spans_snapshot = list(self._spans)  # 快照副本
        return spans_snapshot

    # ==================== Spans 管理 ====================

    def on_step_start(self, step_name: str) -> dict[str, int]:
        """记录执行步骤的开始 —— 创建新 Span 的起始标记。

        Args:
            step_name: 步骤名称（如 "think", "tool_call", "final_answer"）。

        Returns:
            {"index": 当前 Span 在缓冲区的索引位置}。
        """
        index = len(self._spans)  # 当前 Span 的数组索引
        self._spans.append({
            "span_id": uuid.uuid4().hex[:16],  # 16 位 Span ID
            "name": step_name,
            "start_time": datetime.now(timezone.utc).isoformat(),  # ISO 8601 时间戳
            "end_time": None,  # 将在 on_step_end 中填充
            "attributes": {},  # 扩展属性
        })
        return {"index": index}

    def on_step_end(self, index: int, attributes: dict[str, Any] | None = None):
        """完成执行步骤的记录 —— 填充 Span 的结束时间和属性。

        Args:
            index: on_step_start 返回的 Span 索引。
            attributes: 扩展属性（如工具结果、Token 数等）。
        """
        if index < len(self._spans):
            self._spans[index]["end_time"] = datetime.now(timezone.utc).isoformat()  # 标记结束
            if attributes:
                self._spans[index]["attributes"].update(attributes)  # 合并属性

    # ==================== 上报方法 ====================

    async def report_session(
        self,
        agent_name: str,
        status: str = "completed",
        metadata: dict | None = None,
    ):
        """向 AgentScope 上报一次完整的会话 Trace。

        包含所有 Spans 和元数据的完整 Trace payload。

        Args:
            agent_name: Agent 名称标识。
            status: 会话结束状态 —— "completed" | "error" | "cancelled"。
            metadata: 额外的元数据。
        """
        if not self.enabled:
            return  # AgentScope 未启用时跳过

        try:
            httpx = self._ensure_httpx()
            payload = {
                "trace_id": self._session_id,          # Trace 统一 ID
                "agent_name": agent_name,               # Agent 标识
                "status": status,                       # 完成状态
                "started_at": datetime.fromtimestamp(   # 会话开始时间
                    self._start_time, tz=timezone.utc
                ).isoformat(),
                "finished_at": datetime.now(timezone.utc).isoformat(),  # 会话结束时间
                "spans": self._spans,                   # 所有步骤 Span
                "metadata": metadata or {},
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(self.endpoint, json=payload)
                response.raise_for_status()
        except Exception as e:
            logger.warning("agentscope.report_error", error=str(e))  # 上报失败不影响主流程

    async def report_agent_registry(
        self,
        agent_name: str,
        tools: list[dict[str, str]],
        models: list[dict[str, str]],
        config: dict | None = None,
    ):
        """向 AgentScope 上报 Agent 发现注册表。

        包含 Agent 的元信息：工具集、模型配置等，
        用于 AgentScope 平台的 Agent 目录和发现功能。

        Args:
            agent_name: Agent 名称。
            tools: 工具列表，每项含 name、description 等。
            models: 可用模型列表，每项含 provider、model_name 等。
            config: Agent 配置字典。
        """
        if not self.enabled:
            return  # AgentScope 未启用时跳过

        try:
            httpx = self._ensure_httpx()
            registry_endpoint = self.endpoint.replace("/traces", "/agents")  # Agent 注册表端点
            payload = {
                "agent_name": agent_name,
                "tools": tools,
                "models": models,
                "config": config or {},
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(registry_endpoint, json=payload)
                response.raise_for_status()
        except Exception as e:
            logger.warning("agentscope.registry_error", error=str(e))

    async def close(self):
        """清理 —— 刷新缓冲区并关闭连接。"""
        if not self.enabled:
            return
        self._spans.clear()  # 清空 Span 缓冲区
        logger.info("agentscope.reporter_closed")


# 模块级全局 AgentScope 上报器单例
_reporter = AgentScopeReporter()


def get_reporter() -> AgentScopeReporter:
    """获取全局 AgentScopeReporter 单例。

    Returns:
        AgentScopeReporter 实例。
    """
    return _reporter