"""observability.logger - structlog 结构化日志配置模块。

本模块负责在应用启动时配置 structlog 结构化日志系统，
支持 JSON 和 Console 两种输出格式。配置完成后，
其他模块可通过 structlog.get_logger() 获取已配置的日志记录器。
同时会将标准库 logging 的输出桥接到 structlog 渲染管线中。
"""

import sys
from typing import Any

import structlog

from src.config.settings import get_settings


def setup_logging() -> None:
    """配置 structlog 日志系统 —— 在应用启动时调用一次。

    根据配置项 observability.log_format 决定渲染器类型：
    - "console": 使用彩色控制台输出
    - "json": 使用 JSON 格式输出（默认，适合生产环境日志收集）

    配置项 observability.log_level 控制日志级别，默认为 INFO。
    """
    settings = get_settings()
    log_level = settings.get("observability.log_level", "INFO").upper()  # 从配置读取日志级别，默认 INFO
    log_format = settings.get("observability.log_format", "json")        # 从配置读取日志格式，默认 JSON

    # 时间戳处理器 —— 使用 ISO 8601 格式
    timestamper = structlog.processors.TimeStamper(fmt="iso")

    # 共享的处理器链 —— 所有日志记录都会经过这些处理器
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,   # 合并 contextvars 中的上下文变量到日志
        structlog.processors.add_log_level,         # 添加日志级别字段
        timestamper,                                # 添加 ISO 格式时间戳
        structlog.processors.CallsiteParameterAdder(
            [
                structlog.processors.CallsiteParameter.FILENAME,  # 添加调用源文件名
                structlog.processors.CallsiteParameter.LINENO,     # 添加调用源行号
            ]
        ),
    ]

    # 根据配置选择渲染器
    if log_format == "console":
        renderer = structlog.dev.ConsoleRenderer()  # 彩色控制台渲染器
    else:
        renderer = structlog.processors.JSONRenderer()  # JSON 渲染器

    # 配置 structlog 主模块
    structlog.configure(
        processors=shared_processors
        + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,  # 包装为 stdlib 兼容格式
        ],
        context_class=dict,                             # 使用普通字典存储上下文
        logger_factory=structlog.stdlib.LoggerFactory(),  # 使用标准库 Logger 工厂
        wrapper_class=structlog.stdlib.BoundLogger,     # 使用 BoundLogger 包装类
        cache_logger_on_first_use=True,                 # 首次使用后缓存 Logger 实例
    )

    # 配置标准库 logging 使其与 structlog 协同工作
    import logging

    # 创建 ProcessorFormatter 桥接标准库日志到 structlog 渲染
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,  # 前置处理器：为标准库日志添加结构化字段
        processor=renderer,                   # 最终渲染器
    )

    # 配置 stdout 输出处理器
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    # 替换根 Logger 的处理器，确保所有标准库日志也走 structlog 管线
    root_logger = logging.getLogger()
    root_logger.handlers = [handler]
    root_logger.setLevel(log_level)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """获取结构化日志记录器实例。

    Args:
        name: 日志记录器名称，默认为调用模块的 __name__。

    Returns:
        配置好的 structlog.stdlib.BoundLogger 实例。
    """
    return structlog.get_logger(name or __name__)