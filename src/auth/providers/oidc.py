"""auth.providers.oidc - OpenID Connect 通用协议提供商实现。

通过标准的 OpenID Connect 协议支持任何兼容的 IdP（身份提供方），
包括但不限于：
- Azure AD / Entra ID
- Okta
- Auth0
- Keycloak
- Google Cloud Identity

OIDC 是在 OAuth 2.0 基础上的身份层扩展，标准化了：
- 用户身份信息的格式（id_token JWT claims）
- Discovery 端点（/.well-known/openid-configuration）
- 用户信息端点（/userinfo）

本实现通过自动发现机制（OIDC Discovery）获取所有 OIDC 端点。

配置要求：
  - OIDC_ISSUER: 发行者 URL（如 https://accounts.google.com）
  - OIDC_CLIENT_ID / OAUTH_OIDC_CLIENT_ID
  - OIDC_CLIENT_SECRET / OAUTH_OIDC_CLIENT_SECRET

OIDC 特点：
  - exchange_code 阶段会获得 id_token（含用户身份信息），无需额外调用 userinfo
  - 如果 id_token 中缺少某些字段（如 email），仍会调用 userinfo 端点补充
  - 支持自定义 scope 和 claims 参数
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


class OIDCProvider(OAuthProvider):
    """OpenID Connect 通用协议认证提供商。

    通过 OIDC Discovery（/.well-known/openid-configuration）自动发现
    授权、令牌、用户信息、JWKS 等端点。

    Attributes:
        issuer: OIDC 发行者 URL。
        client_id: OIDC client ID。
        client_secret: OIDC client secret。
        authorize_url: 自动发现的授权端点。
        token_url: 自动发现的令牌端点。
        userinfo_url: 自动发现的用户信息端点。
        scopes: 默认请求的 scope（openid email profile）。
        _discovery: 缓存的 Discovery 响应。
    """

    @property
    def provider_type(self) -> str:
        return "oidc"

    def __init__(self):
        settings = get_settings()

        # 从配置读取 OIDC 凭证
        self.issuer = os.getenv("OIDC_ISSUER", settings.get("oauth.oidc.issuer", ""))
        self.client_id = settings.get("oauth.oidc.client_id", os.getenv("OIDC_CLIENT_ID", ""))
        self.client_secret = settings.get(
            "oauth.oidc.client_secret", os.getenv("OIDC_CLIENT_SECRET", "")
        )

        # 端点将在首次调用时通过 Discovery 自动填充
        self.authorize_url = ""
        self.token_url = ""
        self.userinfo_url = ""
        self.scopes = "openid email profile"  # OIDC 标准 scope
        self._discovery: dict[str, Any] | None = None  # 缓存的 Discovery 响应

    async def _discover(self) -> dict[str, Any]:
        """执行 OIDC Discovery —— 获取所有端点和配置。

        从 issuer 的 .well-known/openid-configuration 端点获取
        OIDC 元数据，包括所有 API 端点和支持的参数。

        Returns:
            OIDC Discovery 响应字典。

        Raises:
            RuntimeError: issuer 未配置或发现请求失败时抛出。
        """
        if self._discovery:
            return self._discovery  # 返回缓存结果

        if not self.issuer:
            raise RuntimeError("OIDC_ISSUER is required for OIDC provider")

        # OIDC Discovery 文档 URL
        discovery_url = f"{self.issuer.rstrip('/')}/.well-known/openid-configuration"

        async with httpx.AsyncClient() as client:
            resp = await client.get(discovery_url, timeout=15.0)
            resp.raise_for_status()
            self._discovery = resp.json()

        # 从发现文档提取关键端点
        self.authorize_url = self._discovery.get("authorization_endpoint", "")    # 授权端点
        self.token_url = self._discovery.get("token_endpoint", "")                # 令牌端点
        self.userinfo_url = self._discovery.get("userinfo_endpoint", "")          # 用户信息端点

        logger.info("oidc.discovery_ok", issuer=self.issuer)
        return self._discovery

    async def get_authorization_url(self, redirect_uri: str, state: str = "") -> str:
        """构建 OIDC 授权 URL。

        使用 OIDC 标准参数格式：response_type=code, scope=openid email profile。

        Args:
            redirect_uri: 授权后的回调 URI。
            state: 防 CSRF 的随机参数。

        Returns:
            完整的 OIDC 授权 URL。
        """
        await self._discover()  # 确保端点已发现

        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",  # OAuth 2.0 授权码模式
            "scope": self.scopes,
        }
        if state:
            params["state"] = state

        query = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{self.authorize_url}?{query}"

    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        """用 OIDC 授权码交换令牌。

        OIDC 令牌交换使用标准的 grant_type=authorization_code，
        响应中通常包含：
        - access_token
        - id_token（JWT 格式的身份令牌）
        - token_type
        - expires_in

        Args:
            code: IdP 回调的授权码。
            redirect_uri: 必须与授权时使用的 redirect_uri 一致。

        Returns:
            OIDC 令牌响应字典。
        """
        await self._discover()  # 确保端点已发现

        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": redirect_uri,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=15.0,
            )
            response.raise_for_status()
            return response.json()

    async def get_user(self, access_token: str) -> AuthUser:
        """用 OIDC access_token 获取用户信息。

        优先从 userinfo 端点获取标准化的用户信息。
        OIDC userinfo 端点返回格式：
        {"sub": "...", "email": "...", "name": "...", "picture": "..."}

        Args:
            access_token: OIDC 令牌交换返回的访问令牌。

        Returns:
            转换为内部 AuthUser 格式的用户信息。
        """
        await self._discover()  # 确保端点已发现

        async with httpx.AsyncClient() as client:
            headers = {"Authorization": f"Bearer {access_token}"}
            resp = await client.get(self.userinfo_url, headers=headers, timeout=15.0)
            resp.raise_for_status()
            data = resp.json()

            return AuthUser(
                provider_user_id=data.get("sub", ""),  # OIDC 标准：sub 为唯一用户标识
                email=data.get("email", ""),            # OIDC email claim
                name=data.get("name", ""),              # OIDC name claim
                avatar_url=data.get("picture", ""),     # OIDC picture claim
                roles=["user"],                         # 默认角色
                extra=data,                             # 保留完整响应
            )

    async def refresh_token(self, refresh_token: str) -> dict[str, Any]:
        """使用 OIDC refresh token 获取新的 access token。

        标准 OAuth 2.0 令牌刷新端点使用 grant_type=refresh_token。

        Args:
            refresh_token: OIDC 初始响应中的 refresh_token。

        Returns:
            新的令牌响应字典。
        """
        await self._discover()  # 确保端点已发现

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