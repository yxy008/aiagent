"""FastAPI 应用工厂模块。

负责创建和配置 FastAPI 应用实例，包括中间件注册、路由注册、
生命周期管理（启动/关闭时的资源初始化与清理）。
"""

import os
# asynccontextmanager 用于将异步生成器函数转换为异步上下文管理器
from contextlib import asynccontextmanager

from fastapi import FastAPI
# CORS 中间件，用于处理跨域请求
from fastapi.middleware.cors import CORSMiddleware

# Agent 运行时：管理与 LLM 的交互、工具执行、会话存储等核心逻辑
from src.agent.runtime import AgentRuntime, get_runtime
# 自定义中间件：API Key 认证
from src.api.middleware.auth import APIKeyMiddleware
# 自定义中间件：请求关联 ID，用于日志追踪
from src.api.middleware.correlation_id import CorrelationIDMiddleware
# 全局异常处理器注册函数
from src.api.middleware.error_handler import register_error_handlers
# 自定义中间件：基于令牌桶的速率限制
from src.api.middleware.rate_limit import RateLimitMiddleware
# 各业务路由模块
from src.api.routes import agent, admin, sessions, tools, multimodal, feedback, eval as eval_routes, auth_routes, mcp, safety, observability, memory_routes, multi_agent
# WebSocket 路由
from src.api.websocket import router as ws_router
# 配置初始化函数
from src.config.settings import init_settings
# 日志配置函数
from src.observability.logger import setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理器。

    管理 FastAPI 应用启动和关闭时的资源初始化与清理。
    启动阶段：初始化配置、日志、Agent 运行时、SSO 认证（如果启用）。
    关闭阶段：清理认证处理器、释放 Agent 运行时资源。

    Args:
        app: FastAPI 应用实例
    """
    # ===== Startup：应用启动时的初始化逻辑 =====
    # 初始化全局配置（加载配置文件和环境变量）
    init_settings()
    # 配置结构化日志系统
    setup_logging()
    # 创建 Agent 运行时实例并挂载到 app.state 上，供各路由通过依赖注入使用
    app.state.agent = AgentRuntime()
    print(f"[TRACE][app] FastAPI lifespan 启动完成 | AgentRuntime 已创建")

    # 如果配置中启用了 SSO 认证，则初始化认证处理器
    # 动态导入避免在不需要认证时加载多余模块
    config = __import__("src.config.settings", fromlist=["get_settings"]).get_settings()
    if config.get("auth.enabled", False):  # 仅在认证功能启用时执行
        from src.auth.handler import AuthHandler  # SSO 认证处理器
        from src.auth.middleware import AuthMiddleware  # 认证中间件

        auth_handler = AuthHandler()  # 实例化认证处理器

        # 如果配置了 OIDC（OpenID Connect）提供者，则注册
        if config.get("auth.oidc.enabled", False):
            auth_handler.register_oidc_provider(
                name=config.get("auth.oidc.name", "oidc"),  # 提供者名称
                client_id=config.get("auth.oidc.client_id", ""),  # OIDC 客户端 ID
                client_secret=config.get("auth.oidc.client_secret", ""),  # OIDC 客户端密钥
                discovery_url=config.get("auth.oidc.discovery_url", ""),  # OIDC 发现端点 URL
                redirect_uri=config.get("auth.oidc.redirect_uri", ""),  # 登录回调地址
            )

        # 如果配置了 Google 登录提供者，则注册
        if config.get("auth.google.enabled", False):
            auth_handler.register_google_provider(
                client_id=config.get("auth.google.client_id", ""),  # Google OAuth 客户端 ID
                client_secret=config.get("auth.google.client_secret", ""),  # Google OAuth 客户端密钥
                redirect_uri=config.get("auth.google.redirect_uri", ""),  # Google 登录回调地址
            )

        # 如果配置了 GitHub 登录提供者，则注册
        if config.get("auth.github.enabled", False):
            auth_handler.register_github_provider(
                client_id=config.get("auth.github.client_id", ""),  # GitHub OAuth 客户端 ID
                client_secret=config.get("auth.github.client_secret", ""),  # GitHub OAuth 客户端密钥
                redirect_uri=config.get("auth.github.redirect_uri", ""),  # GitHub 登录回调地址
            )

        # 将认证处理器挂载到 app.state，供认证路由使用
        app.state.auth_handler = auth_handler

        # 如果配置为保护所有路由，则全局启用认证中间件
        if config.get("auth.protect_all", False):
            app.add_middleware(AuthMiddleware, auth_handler=auth_handler)

    # yield 将控制权交给 FastAPI，之后的部分在应用关闭时执行
    yield
    # ===== Shutdown：应用关闭时的清理逻辑 =====
    # 关闭认证处理器（如关闭数据库连接等）
    if hasattr(app.state, "auth_handler") and app.state.auth_handler:
        await app.state.auth_handler.close()
    # 释放 Agent 运行时引用，允许垃圾回收
    app.state.agent = None


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用实例。

    执行顺序：
    1. 初始化配置
    2. 创建 FastAPI 实例
    3. 注册 CORS 中间件
    4. 按优先级注册自定义中间件（后添加的先执行）
    5. 注册全局异常处理器
    6. 注册各业务路由

    Returns:
        配置完成的 FastAPI 应用实例，可直接用于 uvicorn 启动
    """
    # 初始化配置（确保在创建 app 之前配置已加载）
    init_settings()
    config = __import__("src.config.settings", fromlist=["get_settings"]).get_settings()

    # 创建 FastAPI 应用实例
    app = FastAPI(
        title="Enterprise AI Agent",  # API 文档标题
        description="Multi-tool AI Agent with ReAct reasoning — web search, calculator, weather, stocks, and browser automation.",  # API 描述
        version="0.1.0",  # API 版本号
        lifespan=lifespan,  # 生命周期管理器
        docs_url="/docs",  # Swagger UI 文档路径
        redoc_url="/redoc",  # ReDoc 文档路径
    )

    # ── CORS 跨域配置 ──
    origins = config.get("api.cors_origins", ["*"])  # 从配置读取允许的源，默认允许所有
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,  # 允许的来源域名列表
        allow_credentials=True,  # 允许携带 Cookie 和认证信息
        allow_methods=["*"],  # 允许所有 HTTP 方法
        allow_headers=["*"],  # 允许所有请求头
    )

    # ── 自定义中间件注册（后添加的先执行，即 Starlette 中间件栈是后进先出）──
    # 关联 ID 中间件：为每个请求生成唯一标识，便于日志追踪
    app.add_middleware(CorrelationIDMiddleware)

    # 速率限制中间件：基于配置的每分钟请求数进行令牌桶限流
    if config.get("rate_limit.enabled", False):  # 仅当配置启用速率限制时注册
        rpm = config.get("rate_limit.requests_per_minute", 60)  # 每分钟允许的请求数
        app.add_middleware(RateLimitMiddleware, requests_per_minute=rpm)

    # API Key 认证中间件：通过环境变量 AIAGENT_API_KEY 进行密钥验证
    api_key = os.getenv("AIAGENT_API_KEY", "")  # 从环境变量读取 API 密钥
    if api_key:  # 仅当设置了 API Key 时才启用认证中间件
        app.add_middleware(APIKeyMiddleware, api_key=api_key)

    # ── 全局异常处理器 ──
    # 注册 HTTP 异常、请求验证异常、未处理异常的全局处理器
    register_error_handlers(app)

    # ── 业务路由注册 ──
    app.include_router(agent.router)        # Agent 对话路由（/agent/chat, /agent/chat/stream）
    app.include_router(sessions.router)     # 会话管理路由（/sessions）
    app.include_router(tools.router)        # 工具查询路由（/tools）
    app.include_router(admin.router)        # 管理路由（/admin/health, /admin/config）
    app.include_router(multimodal.router)   # 多模态路由（/agent/chat/multimodal, /agent/audio/*）
    app.include_router(feedback.router)     # RLHF 反馈路由（/agent/feedback, /agent/feedback/*）
    app.include_router(feedback.admin_router)  # RLHF 管理员路由（/admin/preferences/export）
    app.include_router(eval_routes.router)  # 评估路由
    app.include_router(auth_routes.router)  # 认证路由
    app.include_router(mcp.router)           # MCP 服务器管理路由
    app.include_router(safety.router)        # 安全护栏路由
    app.include_router(observability.router) # 可观测性路由
    app.include_router(memory_routes.router) # 长期记忆路由
    app.include_router(multi_agent.router)   # 多 Agent 协作路由
    app.include_router(ws_router)           # WebSocket 路由（/ws/{session_id}）

    return app