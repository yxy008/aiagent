"""auth.providers.google - Google OAuth 2.0 提供商实现。

通过 Google OAuth 2.0 实现用户认证。
使用标准的 OAuth 2.0 授权码流程。

OAuth 流程：
1. 用户点击 "Login with Google"
2. 前端重定向到 https://accounts.google.com/o/oauth2/v2/auth
3. 用户在 Google 的同意页面完成授权
4. Google 回调 → 前端获得 authorization code
5. 后端用 code 向 https://oauth2.googleapis.com/token 交换 access_token 和 id_token
6. 后端验证 id_token 或在 access_token 后调用 https://www.googleapis.com/oauth2/v3/userinfo

配置要求：
  - GOOGLE_CLIENT_ID / OAUTH_GOOGLE_CLIENT_ID
  - GOOGLE_CLIENT_SECRET / OAUTH_GOOGLE_CLIENT_SECRET

Google OAuth 特殊性：
- 交换 code 时可能同时返回 id_token（JWT 格式的身份信息）
- access_token 不包含 JWT 格式但可用于调用 Google API
- email 和 profile scope 用于获取用户基本信息
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from src.auth.providers.base import OAuthProvider
from src.auth.types import AuthUser
from src.config.settings import get_settings

import structlog

logger = structlog.get_logger(__name__)


class GoogleProvider(OAuthProvider):
    """Google OAuth 2.0 认证提供商。

    Google 的授权和令牌端点是 OAuth 2.0 标准格式。
    userinfo 端点是 OpenID Connect 兼容的。

    Attributes:
        client_id: Google OAuth client ID。
        client_secret: Google OAuth client secret。
        authorize_url: Google 授权端点。
        token_url: Google 令牌端点。
        userinfo_url: Google 用户信息端点。
        scopes: 默认请求的 scope（openid email profile）。
    """

    @property
    def provider_type(self) -> str:
        return "google"

    def __init__(self):
        settings = get_settings()
        # 从配置读取 Google OAuth 凭证
        self.client_id = settings.get(
            "oauth.google.client_id",
            os.getenv("GOOGLE_CLIENT_ID", ""),
        )
        self.client_secret = settings.get(
            "oauth.google.client_secret",
            os.getenv("GOOGLE_CLIENT_SECRET", ""),
        )
        # Google OAuth 2.0 端点
        self.authorize_url = "https://accounts.google.com/o/oauth2/v2/auth"
        self.token_url = "https://oauth2.googleapis.com/token"
        self.userinfo_url = "https://www.googleapis.com/oauth2/v3/userinfo"  # OpenID Connect 用户信息端点
        # 默认请求的作用域 —— openid 用于获取 id_token
        self.scopes = "openid email profile"

    async def get_authorization_url(self, redirect_uri: str, state: str = "") -> str:
        """构建 Google OAuth 2.0 授权 URL。

        Args:
            redirect_uri: 授权后的回调 URI。
            state: 防 CSRF 的随机参数。

        Returns:
            https://accounts.google.com/o/oauth2/v2/auth?...
        """
        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",       # 请求授权码
            "scope": self.scopes,
            "access_type": "offline",       # 请求 refresh token（离线访问）
            "prompt": "consent",            # 强制显示同意页面（确保获取 refresh token）
        }
        if state:
            params["state"] = state

        query = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{self.authorize_url}?{query}"

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        """用 Google OAuth 授权码交换令牌。

        Google 返回的 JSON 可能包含：
        - access_token
        - id_token（JWT 格式的身份令牌，含 email, name, sub 等）
        - refresh_token
        - token_type
        - expires_in

        Args:
            code: Google 回调的授权码。
            redirect_uri: 必须与授权时使用的 redirect_uri 一致。

        Returns:
            Google 令牌响应字典。
        """
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "code": code,
                    "grant_type": "authorization_code",  # OAuth 2.0 标准 grant type
                    "redirect_uri": redirect_uri,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=15.0,
            )
            response.raise_for_status()
            return response.json()

    async def get_user(self, access_token: str) -> AuthUser:
        """用 Google access_token 获取用户个人信息。

        调用 Google OAuth2 userinfo 端点获取：
        - sub（Google 用户 ID）
        - email（已验证的邮箱）
        - name（全名）
        - picture（头像 URL）

        Args:
            access_token: Google OAuth 返回的访问令牌。

        Returns:
            转换为内部 AuthUser 格式的用户信息。
        """
        async with httpx.AsyncClient() as client:
            headers = {"Authorization": f"Bearer {access_token}"}  # 使用 Bearer Token
            resp = await client.get(self.userinfo_url, headers=headers, timeout=15.0)
            resp.raise_for_status()
            data = resp.json()

            return AuthUser(
                provider_user_id=data.get("sub", ""),   # Google 的 sub 字段是唯一用户 ID
                email=data.get("email", ""),             # Google 邮箱已验证
                name=data.get("name", ""),               # 全名
                avatar_url=data.get("picture", ""),      # Google 头像 URL
                roles=["user"],                          # 默认角色
                extra=data,                              # 保留完整响应数据
            )

    async def refresh_token(self, refresh_token: str) -> dict[str, Any]:
        """使用 Google refresh token 获取新的 access token。

        Google 的刷新端点需要 grant_type=refresh_token。

        Args:
            refresh_token: Google OAuth 初始响应中的 refresh_token。

        Returns:
            新的令牌响应字典（access_token、expires_in 等）。
        """
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
                timeout=15.0,
            )
            response.raise_for_status()
            return response.json()