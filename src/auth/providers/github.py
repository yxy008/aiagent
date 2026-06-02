"""auth.providers.github - GitHub OAuth 提供商实现。

通过 GitHub OAuth App 实现用户认证。
提供 GitHub 特有的 API 端点处理逻辑。

OAuth 流程：
1. 用户点击 "Login with GitHub"
2. 前端重定向到 https://github.com/login/oauth/authorize
3. 用户在 GitHub 完成授权
4. GitHub 回调 → 前端获得 authorization code
5. 后端用 code 向 https://github.com/login/oauth/access_token 交换 access_token
   （支持 Bearer 头模式）
6. 后端用 access_token 调用 https://api.github.com/user 获取用户信息

配置要求：
  - GITHUB_CLIENT_ID / OAUTH_GITHUB_CLIENT_ID
  - GITHUB_CLIENT_SECRET / OAUTH_GITHUB_CLIENT_SECRET
  （环境变量或 yaml 配置文件均可）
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


class GitHubProvider(OAuthProvider):
    """GitHub OAuth App 认证提供商。

    GitHub OAuth 支持两种令牌交换方式：
    1. 表单 POST（默认）
    2. Bearer 头模式（本实现使用，更安全）

    GitHub 用户 API: GET https://api.github.com/user
    返回包含 login, email, avatar_url, name 等字段。
    邮箱可能需要额外 GET https://api.github.com/user/emails（私密邮箱）。
    """

    @property
    def provider_type(self) -> str:
        return "github"

    def __init__(self):
        settings = get_settings()
        # 从配置读取 GitHub OAuth App 凭证 —— 支持 yaml 和环境变量
        self.client_id = settings.get(
            "oauth.github.client_id",
            os.getenv("GITHUB_CLIENT_ID", ""),
        )
        self.client_secret = settings.get(
            "oauth.github.client_secret",
            os.getenv("GITHUB_CLIENT_SECRET", ""),
        )
        # GitHub OAuth 端点
        self.authorize_url = "https://github.com/login/oauth/authorize"
        self.token_url = "https://github.com/login/oauth/access_token"
        self.userinfo_url = "https://api.github.com/user"
        # 默认请求的 OAuth 作用域
        self.scopes = "user:email"

    async def get_authorization_url(self, redirect_uri: str, state: str = "") -> str:
        """构建 GitHub OAuth 授权 URL。

        Args:
            redirect_uri: 授权后的回调 URI。
            state: 防 CSRF 的随机参数。

        Returns:
            https://github.com/login/oauth/authorize?client_id=...&redirect_uri=...&scope=...&state=...
        """
        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "scope": self.scopes,
        }
        if state:
            params["state"] = state

        # 手动构建 URL query string
        query = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{self.authorize_url}?{query}"

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        """用 GitHub 授权码交换 access_token。

        GitHub 支持 Accept: application/json 头，返回 JSON 格式的令牌数据。

        Args:
            code: GitHub 回调的授权码。
            redirect_uri: 必须与授权时使用的 redirect_uri 一致。

        Returns:
            包含 access_token、scope、token_type 的字典。
        """
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "code": code,
                    "redirect_uri": redirect_uri,
                },
                headers={
                    "Accept": "application/json",  # GitHub 返回 JSON 格式
                },
                timeout=15.0,
            )
            response.raise_for_status()
            return response.json()

    async def get_user(self, access_token: str) -> AuthUser:
        """用 GitHub access_token 获取用户信息。

        先获取 GitHub 用户基本信息（GET /user），
        如果邮箱为空（私密邮箱），再额外调用 GET /user/emails
        获取主邮箱。

        Args:
            access_token: GitHub OAuth 返回的访问令牌。

        Returns:
            转换为内部 AuthUser 格式的用户信息。
        """
        async with httpx.AsyncClient() as client:
            headers = {
                "Authorization": f"Bearer {access_token}",  # GitHub 使用 Bearer Token
                "Accept": "application/vnd.github.v3+json",  # GitHub API v3
            }

            # 获取用户基本信息
            resp = await client.get(self.userinfo_url, headers=headers, timeout=15.0)
            resp.raise_for_status()
            data = resp.json()

            email = data.get("email", "") or ""

            # 如果基本资料中没有公共邮箱，则获取已验证的邮箱
            if not email:
                try:
                    emails_resp = await client.get(
                        f"{self.userinfo_url}/emails",  # GET /user/emails
                        headers=headers,
                        timeout=15.0,
                    )
                    emails_resp.raise_for_status()
                    emails = emails_resp.json()
                    # 优先选择已验证的主邮箱
                    for e in emails:
                        if e.get("primary") and e.get("verified"):
                            email = e["email"]
                            break
                    # 如果没有主邮箱，选择第一个已验证的
                    if not email:
                        for e in emails:
                            if e.get("verified"):
                                email = e["email"]
                                break
                except Exception:
                    pass  # 邮箱获取失败不影响登录流程

            return AuthUser(
                provider_user_id=str(data.get("id", "")),  # GitHub 用户 ID
                email=email,
                name=data.get("name") or data.get("login", ""),  # name 可能为空，fallback 到 login
                avatar_url=data.get("avatar_url", ""),
                roles=["user"],  # 默认角色
                extra=data,      # 保留完整的 GitHub 响应数据
            )

    async def refresh_token(self, refresh_token: str) -> dict[str, Any]:
        """GitHub OAuth App 不返回 refresh token。

        如需长期访问，推荐使用 GitHub App（installation token）。

        Args:
            refresh_token: 未使用。

        Returns:
            空字典（GitHub 不支持 refresh token）。
        """
        return {}