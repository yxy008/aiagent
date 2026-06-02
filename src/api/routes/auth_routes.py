"""api.routes.auth_routes - 认证相关 HTTP API 路由。

提供 OAuth 登录、回调、令牌刷新和用户信息获取的 REST 端点。

端点列表：
  POST /api/v1/auth/login     - 发起 OAuth 登录，获取授权 URL
  POST /api/v1/auth/callback   - OAuth 回调，交换授权码并获取 JWT
  POST /api/v1/auth/refresh    - 刷新访问令牌
  GET  /api/v1/auth/me         - 获取当前登录用户信息（需认证）
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from src.auth.types import LoginRequest, AuthTokenResponse, AuthError
from src.auth.handler import get_auth_handler
from src.auth.middleware import get_current_user

import structlog

logger = structlog.get_logger(__name__)

# 创建认证路由，前缀为 /auth，标签为 auth
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", summary="OAuth 登录 —— 获取授权 URL")
async def login(provider: str, redirect_uri: str = ""):
    """发起 OAuth 登录流程。

    请求体：
        {"provider": "github|google|oidc", "redirect_uri": "..."}

    返回：
        {"authorize_url": "https://..."}

    前端应：
    1. 收到 authorize_url 后将用户重定向到该 URL
    2. 用户完成提供商授权后，提供商会回调 redirect_uri
    3. 前端从 URL 中提取 authorization code
    4. 调用回调端点交换 JWT
    """
    handler = get_auth_handler()
    try:
        return await handler.login(provider, redirect_uri)
    except AuthError as e:
        raise HTTPException(status_code=e.status_code or 400, detail=e.detail)


@router.post("/callback", summary="OAuth 回调 —— 交换 JWT 令牌", response_model=AuthTokenResponse)
async def callback(req: LoginRequest):
    """OAuth 授权码回调处理。

    请求体：
        {
            "provider": "github|google|oidc",
            "code": "authorization_code_from_provider",
            "redirect_uri": "...",
            "state": "..."
        }

    返回：
        {
            "access_token": "eyJ...",
            "refresh_token": "eyJ...",
            "token_type": "Bearer",
            "expires_in": 900,
            "user": {"id": "...", "email": "...", ...}
        }

    前端应：
    1. 将 access_token 存储到本地（localStorage 或 secure cookie）
    2. 在后续 API 请求中添加 Authorization: Bearer <access_token>
    3. 在 access_token 过期时使用 refresh_token 续签
    """
    handler = get_auth_handler()
    try:
        return await handler.callback(req)
    except AuthError as e:
        raise HTTPException(status_code=e.status_code or 401, detail=e.detail)


@router.post("/refresh", summary="刷新访问令牌", response_model=AuthTokenResponse)
async def refresh(refresh_token_value: str):
    """使用刷新令牌续签访问令牌。

    请求体：
        {"refresh_token": "eyJ..."}

    返回：
        {
            "access_token": "eyJ...(new jwt)",
            "refresh_token": "eyJ...(new refresh token)",
            "token_type": "Bearer",
            "expires_in": 900
        }

    前端应：
    1. 在收到 401 响应时尝试刷新令牌
    2. 替换旧的 access_token 和 refresh_token
    3. 如果刷新也失败，引导用户重新登录
    """
    handler = get_auth_handler()
    try:
        return await handler.refresh(refresh_token_value)
    except AuthError as e:
        raise HTTPException(status_code=e.status_code or 401, detail=e.detail)


@router.get("/me", summary="获取当前登录用户信息")
async def me(user=Depends(get_current_user)):
    """获取当前认证用户的详细信息。

    需要 Authorization: Bearer <access_token> 头。

    返回：
        {
            "id": "...",
            "email": "...",
            "name": "...",
            "avatar_url": "...",
            "provider": "github",
            "roles": ["user"]
        }
    """
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "avatar_url": user.avatar_url,
        "provider": user.provider,
        "roles": user.roles,
    }