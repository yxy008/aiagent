"""管理端点 —— 提供服务健康检查、配置信息和运行指标。

端点列表：
- GET /admin/health: 服务健康检查
- GET /admin/config: 获取当前配置（已脱敏处理）
"""

# APIRouter: 路由分组器
# Depends: 依赖注入
# Request: 请求对象
from fastapi import APIRouter, Depends, Request

# AgentRuntime: Agent 运行时实例，用于获取运行状态
from src.agent.runtime import AgentRuntime
# HealthResponse: 健康检查响应的 Pydantic 模型
from src.api.schemas import HealthResponse

# 创建管理路由分组，设置路由前缀和标签
router = APIRouter(prefix="/admin", tags=["Admin"])


async def get_agent(request: Request) -> AgentRuntime:
    """FastAPI 依赖项：从应用状态中获取 AgentRuntime 实例。

    Args:
        request: FastAPI 请求对象

    Returns:
        AgentRuntime 实例
    """
    return request.app.state.agent


@router.get("/health", response_model=HealthResponse)
async def health(agent: AgentRuntime = Depends(get_agent)):
    """健康检查端点。

    返回服务运行状态、当前使用的 LLM 模型和提供商、
    以及已注册的工具数量，用于监控和负载均衡的健康探测。

    Args:
        agent: Agent 运行时实例（依赖注入）

    Returns:
        HealthResponse: 包含状态、模型、提供商和工具数量的信息
    """
    return HealthResponse(
        status="ok",  # 服务正常运行
        model=agent.settings.llm_model,  # 当前使用的 LLM 模型名称
        provider=agent.settings.llm_provider,  # LLM 提供商（如 "openai"）
        tools=agent.tool_registry.tool_count,  # 已注册的工具数量
    )


@router.get("/config")
async def get_config(agent: AgentRuntime = Depends(get_agent)):
    """获取当前运行配置（已脱敏）。

    出于安全考虑，包含 "key"、"secret"、"password"、"token" 等
    敏感关键字的配置值会被替换为 "***REDACTED***"。

    Args:
        agent: Agent 运行时实例（依赖注入）

    Returns:
        dict: 脱敏后的配置字典，按节（section）组织
    """
    raw = agent.settings.raw  # 获取原始配置数据
    safe = {}  # 存储脱敏后的安全配置

    # 遍历每个配置节
    for section, values in raw.items():
        if isinstance(values, dict):  # 配置节的值是一个字典（如 api、auth 节）
            safe_section = {}
            for k, v in values.items():
                # 检查键名是否包含敏感关键字（忽略大小写）
                if any(s in k.lower() for s in ("key", "secret", "password", "token")):
                    safe_section[k] = "***REDACTED***"  # 替换为脱敏标记
                else:
                    safe_section[k] = v  # 非敏感值原样保留
            safe[section] = safe_section
        else:
            # 非字典类型配置值直接保留
            safe[section] = values
    return safe