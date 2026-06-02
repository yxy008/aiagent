"""工具结果归一化器模块 - 将各种工具的原始输出转换为统一的观察格式。

不同工具的输出格式各不相同（字典、列表、字符串、数字等），
本模块确保 LLM 始终以一致的格式看到工具执行结果，无论具体是哪个工具、
输出是什么形状。这样可以简化 LLM 的结果解析逻辑。
"""

import json  # JSON 序列化，将 dict/list 结果转换为可读字符串
from typing import Any

import structlog  # 结构化日志库

logger = structlog.get_logger(__name__)  # 创建模块级日志记录器


def normalize_result(
    tool_name: str,
    tool_call_id: str,
    raw_result: Any,
    status: str = "success",
    error: str | None = None,
    duration_ms: int = 0,
) -> dict[str, Any]:
    """将工具执行结果归一化为统一的观察字典格式。

    不论什么工具、产生什么形状的输出，归一化后都遵循相同的结构，
    使得 LLM 可以可靠地解析和引用工具结果。

    参数：
        tool_name:     产生结果的工具名称（如 "web_search"）
        tool_call_id:  工具调用的唯一标识符，用于关联请求和响应
        raw_result:    工具返回的原始数据（可以是任意类型）
        status:        执行状态："success"、"error"、"timeout" 或 "empty"
        error:         错误信息字符串（仅在失败时提供）
        duration_ms:   执行耗时（毫秒）

    返回：
        归一化的字典，包含以下字段：
        {
            "tool_call_id": str,   # 工具调用 ID
            "tool_name": str,      # 工具名称
            "status": str,         # 执行状态
            "content": str,        # 格式化后的可读内容，供 LLM 阅读
            "data": Any|None,      # 原始数据（仅成功时保留）
            "error": dict|None,    # 结构化错误信息（仅失败时）
            "duration_ms": int,    # 执行耗时
        }
    """
    return {
        "tool_call_id": tool_call_id,        # 回传调用 ID，便于 LLM 关联
        "tool_name": tool_name,              # 工具名称标识
        "status": status,                    # 状态标记
        "content": _format_content(tool_name, raw_result, status, error),  # 人类可读的格式化内容
        "data": raw_result if status == "success" else None,  # 仅成功时保留原始数据
        "error": {
            # 结构化错误信息，便于程序化处理
            "type": "execution_error",          # 错误类型分类
            "message": error,                   # 错误描述
            "retryable": status == "timeout",   # 超时可以重试，其他错误通常不可重试
        } if error else None,                   # 无错误则为 None
        "duration_ms": duration_ms,            # 性能监控数据
    }


def _format_content(
    tool_name: str,
    result: Any,
    status: str,
    error: str | None,
) -> str:
    """格式化人类可读的内容字符串，供 LLM 消费。

    根据不同的执行状态生成不同风格的输出字符串：
    - 错误状态：简要告知失败原因
    - 超时状态：建议用户缩小查询范围或稍后重试
    - 空结果状态：提示没有匹配的数据
    - 成功状态：将结果格式化为 JSON 或字符串

    参数：
        tool_name: 工具名称
        result:    工具返回的原始结果
        status:    执行状态
        error:     错误信息

    返回：
        格式化后的可读字符串
    """
    if status == "error":
        # 错误分支：工具执行过程中发生了异常（如 API 密钥无效、网络错误等）
        return f"Tool '{tool_name}' failed: {error}"
    if status == "timeout":
        # 超时分支：工具执行时间超过限制，建议缩小查询或稍后重试
        return f"Tool '{tool_name}' timed out. Try a more specific query or try again later."
    if status == "empty":
        # 空结果分支：工具成功执行但没有返回任何数据（如搜索无结果、不存在的股票代码）
        return f"Tool '{tool_name}' returned no results. No data exists for the given query."

    # 成功结果格式化分支
    if isinstance(result, (dict, list)):
        # 如果结果是字典或列表，尝试序列化为格式化的 JSON 字符串
        try:
            # ensure_ascii=False 保证中文等非 ASCII 字符正常显示
            # indent=2 使输出美观可读
            return json.dumps(result, ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            # JSON 序列化失败（如结果包含不可序列化的对象），回退到普通字符串
            return str(result)
    # 如果结果不是 dict/list（如纯数字、字符串），直接转为字符串
    return str(result)