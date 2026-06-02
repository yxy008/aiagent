"""auth.middleware - FastAPI 认证中间件 / 依赖项。

提供两种认证集成方式：

1. AuthMiddleware —— Starlette BaseHTTPMiddleware
   对所有请求进行全局认证拦截（不推荐，因为会拦截所有路由）

2. get_current_user —— FastAPI Depends 依赖项
   推荐方式：在需要保护的路由中使用 Depends(get_current_user)
   示例：
       @router.get("/secure")
       async def secured(user: AuthUser = Depends(get_current_user)):
           ...

依赖项从 Authorization 头中提取 Bearer Token，
调用 AuthHandler.get_current_user() 进行验证。
"""

from __future__ import annotations

from typing import Any
from fastapi import Depends, Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from src.auth.handler import AuthHandler, get_auth_handler
from src.auth.types import AuthUser, AuthError

import structlog

logger = structlog.get_logger(__name__)

# 可配置的开放路由路径前缀列表 —— 这些路由跳过认证
# 如静态文件、健康检查、登录/回调端点等
OPEN_ROUTES = ["/api/v1/auth/", "/health", "/static", "/docs", "/openapi.json", "/metrics"]


class AuthMiddleware(BaseHTTPMiddleware):
    """全局认证中间件 —— 拦截所有 HTTP 请求进行令牌验证。

    注意：此中间件会拦截所有请求（包括开放路由），
    对开放路由（OPEN_ROUTES）中的路径跳过验证。
    推荐在不需要全局认证的场景下使用 Depends(get_current_user) 替代。

    Attributes:
        open_prefixes: 跳过认证的 URL 路径前缀列表。
    """

    def __init__(self, app, open_prefixes: list[str] | None = None):
        super().__init__(app)
        self.open_prefixes = open_prefixes or OPEN_ROUTES  # 开放的路径前缀

    def _is_open(self, path: str) -> bool:
        """检查请求路径是否在开放路由列表中。

        Args:
            path: 请求路径。

        Returns:
            路径匹配开放前缀返回 True。
        """
        return any(path.startswith(prefix) for prefix in self.open_prefixes)  # 前缀匹配

    async def dispatch(self, request: Request, call_next) -> Response:
        """中间件主入口 —— 对每次请求执行认证验证。

        流程：
        1. 检查路径是否在开放列表中（是则跳过认证）
        2. 从 Authorization 头提取令牌
        3. 验证令牌有效性
        4. 将用户信息附加到 request.state.user
        5. 继续处理请求

        Args:
            request: FastAPI Request 对象。
            call_next: 下一个中间件/路由处理器。

        Returns:
            HTTP 响应。

        Raises:
            认证失败时返回 401。
        """
        if self._is_open(request.url.path):
            return await call_next(request)  # 开放路由，跳过认证

        auth_header = request.headers.get("Authorization", "")
        if not auth_header:
            return Response(
                status_code=401,
                content='{"detail":"Missing Authorization header"}',
                media_type="application/json",
            )

        try:
            handler = get_auth_handler()
            user = await handler.get_current_user(auth_header)
            request.state.user = user  # 将用户信息附加到 request，后续路由可访问
            return await call_next(request)
        except AuthError as e:
            return Response(
                status_code=e.status_code,
                content=f'{{"detail":"{e.detail}"}}',
                media_type="application/json",
            )


async def get_current_user(request: Request) -> AuthUser:
    """FastAPI 依赖项 —— 验证并返回当前认证用户。

    从 HTTP Authorization 头中提取 Bearer Token 并验证。

    用法:
        @router.get("/me")
        async def me(user: AuthUser = Depends(get_current_user)):
            return {"email": user.email}

    Args:
        request: FastAPI Request 对象，由框架自动注入。

    Returns:
        已验证的 AuthUser。

    Raises:
        HTTPException(401): 认证失败时抛出。
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header:
        raise HTTPException(status_code=401, detail="Missing Authorization header")

    try:
        handler = get_auth_handler()
        return await handler.get_current_user(auth_header)
    except AuthError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)


def require_auth(roles: list[str] | None = None):
    """路由级认证装饰器 —— 验证用户身份并可选检查角色权限。

    用法:
        @router.get("/admin/health")
        @require_auth(roles=["admin"])
        async def admin_health(user: AuthUser = Depends(get_current_user)):
            ...

    Args:
        roles: 允许访问的角色列表。为 None 时仅验证登录状态，不检查角色。

    Returns:
        FastAPI Depends 依赖项。
    """
    async def _check(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if roles:
            user_roles = set(user.roles)
            if not user_roles.intersection(roles):
                raise HTTPException(
                    status_code=403,
                    detail=f"Required roles: {roles}, but user has: {user.roles}",
                )
        return user

    return Depends(_check)