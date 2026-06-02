"""auth.types - 认证模块共享类型定义。

定义了认证系统的核心数据类型，包括：
- User/AuthUser: 已认证用户模型
- LoginRequest: 登录请求体
- AuthTokenResponse: 令牌响应
- AuthError: 认证异常
- ProviderType: OAuth 提供商枚举
- SessionModel: 会话模型
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any


class ProviderType(StrEnum):
    """OAuth 提供商类型枚举。

    - GITHUB: GitHub OAuth App
    - GOOGLE: Google OAuth 2.0
    - OIDC: 通用 OpenID Connect 协议
    """
    GITHUB = "github"
    GOOGLE = "google"
    OIDC = "oidc"


@dataclass
class AuthUser:
    """已认证用户模型。

    包含用户的身份信息、角色权限和提供商来源。

    Attributes:
        id: 用户唯一 ID（由提供商或自定义生成）。
        provider: 登录的 OAuth 提供商类型。
        provider_user_id: 用户在提供商系统中的 ID（如 GitHub user id）。
        email: 用户邮箱。
        name: 用户显示名称。
        avatar_url: 头像 URL。
        roles: 用户角色列表（如 ["admin", "user"]）。
        is_active: 用户是否激活。
        scopes: OAuth 授权的作用域列表。
        extra: 提供商特定的额外数据。
    """

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])  # 16 位 hex ID
    provider: str = ""               # 登录提供商标识
    provider_user_id: str = ""       # 提供商方的用户 ID
    email: str = ""                  # 用户邮箱
    name: str = ""                   # 显示名称
    avatar_url: str = ""             # 头像 URL
    roles: list[str] = field(default_factory=list)  # 角色列表
    is_active: bool = True           # 是否激活
    scopes: list[str] = field(default_factory=list)  # 授权的 OAuth scope
    extra: dict[str, Any] = field(default_factory=dict)  # 额外数据


@dataclass
class LoginRequest:
    """OAuth 登录请求体。

    前端发起登录请求时发送到后端的 payload。

    Attributes:
        provider: 要登录的 OAuth 提供商类型。
        code: OAuth 2.0 授权码（authorization code）。
        redirect_uri: 前端重定向 URI（用于 state 验证）。
        state: OAuth 2.0 state 参数（防 CSRF）。
    """

    provider: str          # OAuth 提供商标识
    code: str              # 授权码
    redirect_uri: str = ""  # 回调 URI
    state: str = ""         # 防 CSRF 的 state 参数


@dataclass
class AuthTokenResponse:
    """认证令牌响应 —— 返回给前端的 JWT 信息。

    Attributes:
        access_token: JWT 访问令牌（短期，如 15 分钟）。
        refresh_token: 刷新令牌（长期，如 7 天），用于无感续期。
        token_type: 令牌类型，固定 "Bearer"。
        expires_in: 令牌过期时间（秒）。
        user: 用户信息摘要。
    """

    access_token: str              # JWT 访问令牌
    refresh_token: str = ""        # 刷新令牌
    token_type: str = "Bearer"     # 令牌类型
    expires_in: int = 900          # 过期秒数（默认 15 分钟）
    user: dict[str, Any] | None = None  # 用户信息


class AuthError(Exception):
    """认证异常 —— 统一的认证错误类型。

    Attributes:
        code: 错误代码（如 "invalid_token", "expired_token"）。
        status_code: HTTP 状态码（默认 401）。
        detail: 人类可读的错误描述。
    """

    def __init__(self, code: str, detail: str = "", status_code: int = 401):
        super().__init__(detail)
        self.code = code              # 错误代码
        self.status_code = status_code  # HTTP 状态码
        self.detail = detail           # 错误描述


@dataclass
class SessionModel:
    """用户会话模型 —— 用于追踪活跃会话。

    Attributes:
        id: 会话唯一 ID。
        user_id: 关联的用户 ID。
        provider: 登录提供商。
        access_token_jti: JWT 令牌的 JTI（JWT ID），用于令牌撤销。
        created_at: 会话创建时间（UTC ISO 8601）。
        expires_at: 会话过期时间（UTC ISO 8601）。
        ip_address: 客户端 IP 地址。
        user_agent: 客户端 User-Agent。
    """

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    user_id: str = ""
    provider: str = ""
    access_token_jti: str = ""   # JWT ID，用于撤销
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    expires_at: str = ""         # 过期时间 ISO 时间戳
    ip_address: str = ""         # 客户端 IP
    user_agent: str = ""         # User-Agent 字符串