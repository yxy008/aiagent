"""auth.providers.base - OAuth 提供商抽象基类。

定义了 OAuth 2.0 / OpenID Connect 提供商的统一接口。
所有提供商实现（GitHub、Google、OIDC）必须实现此接口。

OAuth 2.0 授权码流程：
┌─────────────────────────────────────────────────────────────┐
│  1. 用户点击 "Login with XX"                                 │
│  2. 前端获得 authorize_url，跳转到提供商授权页面              │
│  3. 用户在提供商页面完成授权                                  │
│  4. 提供商回调（带 authorization code）                      │
│  5. 后端用 code 向提供商交换 access_token                     │
│  6. 后端用 access_token 获取用户信息                          │
│  7. 后端签发内部 JWT 给前端                                   │
└─────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from src.auth.types import AuthUser


class OAuthProvider(ABC):
    """OAuth 2.0 提供商抽象基类。

    每个提供商实现需要提供以下信息：
    - provider_type: 提供商类型标识（如 "github"、"google"）
    - client_id: OAuth App 的客户端 ID
    - client_secret: OAuth App 的客户端密钥
    - authorize_url: 授权端点 URL
    - token_url: 令牌交换端点 URL
    - userinfo_url: 用户信息端点 URL
    - scopes: 默认请求的 OAuth 作用域
    """

    @property
    @abstractmethod
    def provider_type(self) -> str:
        """提供商类型标识 —— 如 "github", "google", "oidc"。

        此标识用于 API 请求中指定要使用的提供商。
        """
        ...

    @abstractmethod
    async def get_authorization_url(self, redirect_uri: str, state: str = "") -> str:
        """生成 OAuth 授权页面的完整 URL。

        前端应将用户重定向到此 URL 以开始 OAuth 授权流程。

        Args:
            redirect_uri: 授权完成后提供商标回调的 URI。
            state: 防 CSRF 攻击的随机状态参数。

        Returns:
            完整的授权页面 URL。
        """
        ...

    @abstractmethod
    async def exchange_code(self, code: str, redirect_uri: str) -> dict[str, Any]:
        """用授权码交换访问令牌。

        这是 OAuth 2.0 授权码流程的核心步骤。
        提供商返回的字典通常包含 access_token、token_type、expires_in、scope。

        Args:
            code: 用户授权后提供商回调的授权码。
            redirect_uri: 必须与 get_authorization_url 中使用的 redirect_uri 一致。

        Returns:
            提供商返回的令牌响应字典。
        """
        ...

    @abstractmethod
    async def get_user(self, access_token: str) -> AuthUser:
        """用访问令牌获取提供商上的用户个人信息。

        Args:
            access_token: exchange_code() 返回的访问令牌。

        Returns:
            转换为内部 AuthUser 格式的用户信息。
        """
        ...

    @abstractmethod
    async def refresh_token(self, refresh_token: str) -> dict[str, Any]:
        """用刷新令牌获取新的访问令牌。

        Args:
            refresh_token: 提供商返回的刷新令牌。

        Returns:
            新的令牌响应字典（新的 access_token，可能含新的 refresh_token）。
        """
        ...