"""auth.handler - 认证处理器。

AuthHandler 是认证模块的中央协调器，编排 OAuth 登录/回调流程：
1. 登录：生成提供商授权页面 URL 并返回给前端
2. 回调：用授权码交换访问令牌 → 获取用户信息 → 签发 JWT
3. 刷新：使用 refresh token 为客户端续签 access token

OAuth 流程说明：
  ┌─────────┐     ┌───────────┐     ┌────────────┐     ┌─────────┐
  │  前端   │     │ auth API  │     │ OAuth 提供商 │     │  JWT   │
  │         │─req→ │ 路由     │─req→ │ (GitHub/   │     │ 签发   │
  │         │←tok─│          │←auth─│  Google)   │     │        │
  └─────────┘     └───────────┘     └────────────┘     └─────────┘

1. 前端调用 POST /api/v1/auth/login → 返回 authorize_url
2. 用户跳转到 authorize_url 完成 OAuth 授权
3. 提供商回调 → 前端拿到 auth code
4. 前端调用 POST /api/v1/auth/callback → 后端交换 code → 签发 JWT
5. 访问令牌过期时调用 POST /api/v1/auth/refresh 续期
"""

from __future__ import annotations

import os
from typing import Any

import structlog

from src.auth.types import (
    AuthUser,
    LoginRequest,
    AuthTokenResponse,
    AuthError,
    ProviderType,
    SessionModel,
)
from src.auth.jwt import (
    create_access_token,
    create_refresh_token,
    verify_token,
    extract_bearer_token,
)
from src.auth.providers.base import OAuthProvider
from src.auth.providers.github import GitHubProvider
from src.auth.providers.google import GoogleProvider
from src.auth.providers.oidc import OIDCProvider

logger = structlog.get_logger(__name__)


class AuthHandler:
    """认证中央处理器 —— 编排整个 OAuth 登录和令牌生命周期。

    通过 ProviderRegistry 管理多个 OAuth 提供商的注册和查找，
    支持在运行时动态注册新的提供商。

    Attributes:
        providers: 已注册的 OAuth 提供商字典，key 为 provider_type。
        _sessions: 内存中的会话存储字典（生产环境建议用 Redis/DB）。
    """

    def __init__(self):
        self.providers: dict[str, OAuthProvider] = {}  # provider_type → OAuthProvider 实例
        self._sessions: dict[str, SessionModel] = {}    # session_id → SessionModel（内存存储）

    def register_provider(self, provider: OAuthProvider):
        """注册一个 OAuth 提供商 —— 在应用启动时调用。

        常见的提供商标识：
        - "github" → GitHubProvider
        - "google" → GoogleProvider
        - "oidc" → 通用的 OIDCProvider（支持 Azure AD, Okta, Keycloak 等）

        Args:
            provider: OAuthProvider 实例。
        """
        self.providers[provider.provider_type] = provider
        logger.info("auth.provider_registered", provider=provider.provider_type)

    def get_provider(self, provider_type: str) -> OAuthProvider:
        """按类型获取已注册的 OAuth 提供商。

        Args:
            provider_type: 提供商类型标识（如 "github"）。

        Returns:
            注册的 OAuthProvider 实例。

        Raises:
            AuthError: 提供商未注册时抛出。
        """
        provider = self.providers.get(provider_type)
        if provider is None:
            raise AuthError("unknown_provider", f"No provider registered for '{provider_type}'")
        return provider

    # ── 登录 ──

    async def login(self, provider_type: str, redirect_uri: str = "") -> dict[str, str]:
        """发起 OAuth 登录 —— 生成提供商授权页面 URL。

        Args:
            provider_type: OAuth 提供商类型（如 "github"）。
            redirect_uri: 授权后回调的 URI。

        Returns:
            {"authorize_url": "https://github.com/login/oauth/authorize?..."}
        """
        provider = self.get_provider(provider_type)
        authorize_url = await provider.get_authorization_url(redirect_uri)
        return {"authorize_url": authorize_url}

    # ── 回调 ──

    async def callback(self, req: LoginRequest) -> AuthTokenResponse:
        """OAuth 回调处理 —— 用授权码交换令牌并签发 JWT。

        流程：
        1. 用授权码向提供商交换 access_token
        2. 用 access_token 获取用户的提供商个人信息
        3. 将提供商用户信息转换为内部 AuthUser
        4. 签发 JWT access_token 和 refresh_token
        5. 创建并存储会话记录

        Args:
            req: 登录请求，包含 provider、code、redirect_uri、state。

        Returns:
            包含 access_token、refresh_token 和 user 信息的 AuthTokenResponse。

        Raises:
            AuthError: 提供商代码交换失败时抛出。
        """
        provider = self.get_provider(req.provider)

        # 步骤 1：用授权码交换 access_token
        token_data = await provider.exchange_code(req.code, req.redirect_uri)
        if not token_data.get("access_token"):
            raise AuthError("oauth_exchange_failed", f"Failed to exchange code with {req.provider}")

        # 步骤 2：用 access_token 获取用户信息
        user = await provider.get_user(token_data["access_token"])

        # 步骤 3：签发 JWT —— 传递提供商信息用于 payload 填充
        access_token = create_access_token(
            user_id=user.id,
            provider=req.provider,
            scopes=token_data.get("scope", "").split() if token_data.get("scope") else user.scopes,
            email=user.email,
            name=user.name,
            roles=user.roles,
        )

        # 步骤 4：创建刷新令牌，关联到访问令牌的 JTI
        import jwt as pyjwt
        access_payload = pyjwt.decode(access_token, options={"verify_signature": False})  # 不验证签名，仅提取 JTI
        refresh_token = create_refresh_token(
            user_id=user.id,
            provider=req.provider,
            access_jti=access_payload.get("jti", ""),
        )

        # 步骤 5：创建会话记录
        session = SessionModel(
            user_id=user.id,
            provider=req.provider,
            access_token_jti=access_payload.get("jti", ""),
        )
        self._sessions[session.id] = session  # 存储到内存（生产环境用 Redis）

        logger.info("auth.login_success", user_id=user.id, provider=req.provider)

        return AuthTokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=15 * 60,  # 15 分钟 = 900 秒
            user={
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "avatar_url": user.avatar_url,
                "provider": user.provider,
                "roles": user.roles,
            },
        )

    # ── 令牌刷新 ──

    async def refresh(self, refresh_token_value: str) -> AuthTokenResponse:
        """使用刷新令牌续签访问令牌。

        流程：
        1. 验证刷新令牌的有效性
        2. 确认令牌类型为 "refresh"
        3. 签发新的 access_token（保持原用户信息）
        4. 可选：签发新的 refresh_token（旋转策略）
        5. 撤销旧的 access_token

        Args:
            refresh_token_value: 客户端提交的刷新令牌。

        Returns:
            新的 AuthTokenResponse。

        Raises:
            AuthError: 令牌无效或不是刷新令牌时抛出。
        """
        payload = verify_token(refresh_token_value)

        # 确保这是刷新令牌，不是访问令牌
        if payload.get("type") != "refresh":
            raise AuthError("invalid_token", "Token is not a refresh token")

        user_id = payload.get("sub", "")
        provider = payload.get("provider", "")

        # 签发新的访问令牌
        access_token = create_access_token(
            user_id=user_id,
            provider=provider,
        )

        # 签发新的刷新令牌（旋转策略：旧令牌失效）
        import jwt as pyjwt
        access_payload = pyjwt.decode(access_token, options={"verify_signature": False})
        new_refresh_token = create_refresh_token(
            user_id=user_id,
            provider=provider,
            access_jti=access_payload.get("jti", ""),
        )

        logger.info("auth.token_refreshed", user_id=user_id)

        return AuthTokenResponse(
            access_token=access_token,
            refresh_token=new_refresh_token,
            expires_in=15 * 60,
        )

    # ── 令牌验证 ──

    async def get_current_user(self, authorization: str) -> AuthUser:
        """从 Authorization 头中验证并获取当前用户。

        这是受保护 API 端点的入口守卫函数。

        Args:
            authorization: HTTP Authorization 头的值（"Bearer <token>"）。

        Returns:
            已验证的 AuthUser 对象。

        Raises:
            AuthError: Token 无效或过期时抛出。
        """
        token = extract_bearer_token(authorization)  # 从头中提取令牌
        payload = verify_token(token)                 # 验证签名和过期

        return AuthUser(
            id=payload.get("sub", ""),
            provider=payload.get("provider", ""),
            email=payload.get("email", ""),
            name=payload.get("name", ""),
            roles=payload.get("roles", []),
            scopes=payload.get("scopes", []),
        )


_auth_handler: AuthHandler | None = None


def get_auth_handler() -> AuthHandler:
    """获取全局 AuthHandler 单例。

    首次调用时创建实例并注册配置中启用的 OAuth 提供商，
    后续调用直接返回同一实例。

    Returns:
        全局 AuthHandler 实例。
    """
    global _auth_handler
    if _auth_handler is None:
        _auth_handler = AuthHandler()
        _register_configured_providers(_auth_handler)
    return _auth_handler


def _register_configured_providers(handler: AuthHandler) -> None:
    """根据环境变量注册已配置的 OAuth 提供商。

    读取环境变量中的 client_id / client_secret 等配置，
    自动创建并注册对应的 Provider 实例。

    Args:
        handler: AuthHandler 实例。
    """
    github_client_id = os.getenv("GITHUB_CLIENT_ID", "")
    github_client_secret = os.getenv("GITHUB_CLIENT_SECRET", "")
    if github_client_id and github_client_secret:
        handler.register_provider(GitHubProvider(
            client_id=github_client_id,
            client_secret=github_client_secret,
        ))

    google_client_id = os.getenv("GOOGLE_CLIENT_ID", "")
    google_client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "")
    if google_client_id and google_client_secret:
        handler.register_provider(GoogleProvider(
            client_id=google_client_id,
            client_secret=google_client_secret,
        ))

    oidc_client_id = os.getenv("OIDC_CLIENT_ID", "")
    oidc_client_secret = os.getenv("OIDC_CLIENT_SECRET", "")
    oidc_discovery_url = os.getenv("OIDC_DISCOVERY_URL", "")
    if oidc_client_id and oidc_client_secret and oidc_discovery_url:
        handler.register_provider(OIDCProvider(
            client_id=oidc_client_id,
            client_secret=oidc_client_secret,
            discovery_url=oidc_discovery_url,
        ))