"""observability.metrics - Prometheus 指标定义与记录模块。

本模块定义了 Agent 运行时所有需要观测的 Prometheus 指标，包括：
- Counter（计数器）：会话数、工具调用次数、Token 消耗、安全守卫拦截等
- Histogram（直方图）：ReAct 迭代次数分布、LLM 延迟分布、会话时长分布
- Info（信息）：Agent 构建元信息

同时提供了便捷的记录函数和 Prometheus 指标端点响应生成函数。
"""

from prometheus_client import Counter, Histogram, Info, generate_latest
from fastapi import Response

# ==================== Agent 级别指标 ====================

# Counter：Agent 会话创建总数 —— 单调递增计数器
agent_sessions_total = Counter(
    "agent_sessions_total",
    "Total number of agent sessions created",
)

# Histogram：每次用户交互的 ReAct 循环迭代次数分布
# 桶边界设计覆盖典型的 1~15 次迭代范围
agent_react_iterations = Histogram(
    "agent_react_iterations",
    "Number of ReAct loop iterations per user turn",
    buckets=[1, 2, 3, 5, 7, 10, 15],
)

# Counter：工具调用总次数 —— 带 tool_name 和 status 标签
# status 标签值：success / error
agent_tool_invocations = Counter(
    "agent_tool_invocations_total",
    "Total tool invocations",
    ["tool_name", "status"],
)

# Histogram：LLM API 调用延迟分布（秒）—— 按模型分组
# 桶边界覆盖 0.1s ~ 30s 范围
agent_llm_latency = Histogram(
    "agent_llm_latency_seconds",
    "LLM API call latency in seconds",
    ["model"],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0],
)

# Counter：Token 消耗总量 —— 按模型和类型（input/output）分组
agent_tokens_consumed = Counter(
    "agent_tokens_consumed_total",
    "Total tokens consumed",
    ["model", "type"],
)

# Counter：安全守卫拦截总数 —— 按 guard_type（input/output）和 guard_name 分组
agent_guard_blocks = Counter(
    "agent_guard_blocks_total",
    "Total guardrail blocks",
    ["guard_type", "guard_name"],
)

# Counter：速率限制触发总次数
agent_rate_limit_hits = Counter(
    "agent_rate_limit_hits_total",
    "Total rate limit hits",
)

# ==================== 会话指标 ====================

# Histogram：会话持续时间分布（秒）—— 桶覆盖 10 秒到 30 分钟
agent_session_duration = Histogram(
    "agent_session_duration_seconds",
    "Session duration in seconds",
    buckets=[10, 30, 60, 120, 300, 600, 1800],
)

# ==================== Agent 信息 ====================

# Info：Agent 构建信息 —— 非时序元数据指标，用于标识模型版本
agent_info = Info("agent", "Agent build information")


def setup_metrics(model: str, version: str = "0.1.0") -> None:
    """初始化指标静态标签 —— 在应用启动时调用。

    Args:
        model: 当前使用的 LLM 模型名称。
        version: Agent 版本号。
    """
    agent_info.info({"model": model, "version": version})


def record_tool_invocation(tool_name: str, status: str = "success") -> None:
    """记录一次工具调用。

    Args:
        tool_name: 被调用的工具名称。
        status: 调用结果状态，通常为 "success" 或 "error"。
    """
    agent_tool_invocations.labels(tool_name=tool_name, status=status).inc()


def record_llm_call(model: str, latency: float, input_tokens: int, output_tokens: int) -> None:
    """记录一次 LLM API 调用的指标数据。

    同时更新两个指标：
    - agent_llm_latency: 记录调用延迟（观察值）
    - agent_tokens_consumed: 记录输入和输出 Token 消耗量（累加值）

    Args:
        model: 调用的 LLM 模型名称。
        latency: API 调用延迟（秒）。
        input_tokens: 输入（prompt）消耗的 Token 数。
        output_tokens: 输出（completion）消耗的 Token 数。
    """
    agent_llm_latency.labels(model=model).observe(latency)  # Histogram 使用 observe
    agent_tokens_consumed.labels(model=model, type="input").inc(input_tokens)  # Counter 累加输入 token
    agent_tokens_consumed.labels(model=model, type="output").inc(output_tokens)  # Counter 累加输出 token


def record_guard_block(guard_type: str, guard_name: str) -> None:
    """记录一次安全守卫拦截事件。

    Args:
        guard_type: 守卫类型，通常为 "input" 或 "output"。
        guard_name: 触发拦截的守卫名称，如 "prompt_injection"。
    """
    agent_guard_blocks.labels(guard_type=guard_type, guard_name=guard_name).inc()


def get_metrics_response() -> Response:
    """生成 Prometheus 指标端点响应。

    使用 prometheus_client.generate_latest() 生成当前所有已注册指标
    的文本格式数据，返回 media_type="text/plain" 的 Response，
    可直接用作 FastAPI 路由端点的返回值。

    Returns:
        FastAPI Response，内容为 Prometheus 文本格式的指标数据。
    """
    return Response(content=generate_latest(), media_type="text/plain")