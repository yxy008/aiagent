"""observability.tracer - OpenTelemetry 分布式追踪模块。

本模块负责初始化 OpenTelemetry 追踪系统，提供 LLM 调用和工具执行的
自动 Span 创建能力。支持通过环境变量 OTEL_EXPORTER_OTLP_ENDPOINT 
将追踪数据导出到 OTLP 兼容后端（如 Jaeger、Tempo、Datadog）。

主要功能：
- setup_tracing(): 初始化全局 TracerProvider
- get_tracer(): 获取配置好的 Tracer 实例
- trace_llm_call(): 为 LLM API 调用创建追踪 Span
- trace_tool_execution(): 为工具调用创建追踪 Span
"""

import os
from contextlib import asynccontextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import SERVICE_NAME, Resource

import structlog

logger = structlog.get_logger(__name__)

_tracer: trace.Tracer | None = None  # 模块级全局 Tracer 缓存


def setup_tracing(service_name: str = "enterprise-aiagent") -> None:
    """初始化 OpenTelemetry 分布式追踪系统。

    创建 TracerProvider 并配置资源属性（服务名）。
    如果设置了 OTEL_EXPORTER_OTLP_ENDPOINT 环境变量，则会创建 OTLP 导出器
    通过 BatchSpanProcessor 批量上报 Span 数据。
    如果未设置，追踪系统正常运行但不导出 Span（使用默认的空导出器）。

    Args:
        service_name: 服务名称，会作为 Resource 属性写入每个 Span。
    """
    global _tracer

    # 创建 Resource 包含服务名等标识信息
    resource = Resource.create({SERVICE_NAME: service_name})

    # 创建 TracerProvider 并关联 Resource
    provider = TracerProvider(resource=resource)

    # 如果配置了 OTLP 导出端点，则启用 Span 导出
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    if endpoint:
        exporter = OTLPSpanExporter(endpoint=endpoint)  # 创建 OTLP/HTTP 导出器
        provider.add_span_processor(BatchSpanProcessor(exporter))  # 批量处理器可减少网络开销
        logger.info("tracing.enabled", endpoint=endpoint)

    # 设置为全局 TracerProvider
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer(service_name)


def get_tracer() -> trace.Tracer:
    """获取已配置的 Tracer 实例。

    如果尚未初始化，会自动调用 setup_tracing() 进行初始化。
    如果全局 Tracer 为 None，返回一个使用默认服务名的 Tracer。

    Returns:
        OpenTelemetry Tracer 实例。
    """
    global _tracer
    if _tracer is None:
        setup_tracing()  # 延迟初始化
    return _tracer or trace.get_tracer("enterprise-aiagent")


@asynccontextmanager
async def trace_llm_call(model: str, messages_count: int) -> Any:
    """为 LLM API 调用创建追踪 Span —— 用作异步上下文管理器。

    用法:
        async with trace_llm_call("gpt-4o", 5) as span:
            response = await llm_client.chat(...)
            span.set_attribute("llm.response_tokens", ...)

    Args:
        model: 使用的 LLM 模型名称，如 "gpt-4o"、"claude-sonnet-4-6"。
        messages_count: 发送给 LLM 的消息数量。

    Yields:
        当前激活的 Span 对象，调用方可继续添加自定义属性。
    """
    tracer = get_tracer()
    with tracer.start_as_current_span(
        "llm.chat",  # Span 名称，标识为 LLM 聊天调用
        attributes={
            "llm.model": model,              # 模型名称属性
            "llm.messages_count": messages_count,  # 消息数量属性
        },
    ) as span:
        yield span


@asynccontextmanager
async def trace_tool_execution(tool_name: str, arguments: dict[str, Any]) -> Any:
    """为工具执行创建追踪 Span —— 用作异步上下文管理器。

    用法:
        async with trace_tool_execution("web_search", {"query": "..."}) as span:
            result = await tool.execute(...)
            span.set_attribute("tool.result_length", len(str(result)))

    Args:
        tool_name: 工具名称，如 "web_search"、"calculator"。
        arguments: 工具调用参数，截断至 200 字符以避免 Span 过大。

    Yields:
        当前激活的 Span 对象。
    """
    tracer = get_tracer()
    with tracer.start_as_current_span(
        "tool.execute",  # Span 名称，标识为工具执行
        attributes={
            "tool.name": tool_name,               # 工具名称属性
            "tool.arguments": str(arguments)[:200],  # 参数截断到 200 字符
        },
    ) as span:
        yield span