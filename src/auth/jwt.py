"""auth.jwt - JWT 令牌创建与验证管理。

负责 JWT 访问令牌和刷新令牌的：
- 创建（create_access_token / create_refresh_token）
- 验证签名和过期（verify_token）
- 解码 payload（decode_token）
- 解析 Bearer 认证头

JWT 使用 HS256 算法签名，秘钥从环境变量 JWT_SECRET 或配置读取。
生产环境建议使用 RS256 非对称签名以支持分布式验证。
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any

import jwt as pyjwt

from src.config.settings import get_settings
from src.auth.types import AuthError

import structlog

logger = structlog.get_logger(__name__)

# ==================== JWT 配置 ====================

# JWT 签名秘钥 —— 从环境变量读取，开发环境提供默认值
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me-in-production")
JWT_ALGORITHM = "HS256"  # 签名算法

# 令牌有效期
ACCESS_TOKEN_EXPIRE_MINUTES = 15   # 访问令牌：15 分钟（推荐短时效）
REFRESH_TOKEN_EXPIRE_DAYS = 7      # 刷新令牌：7 天（用于无感续期）


def _now() -> datetime:
    """获取当前 UTC 时间，用于令牌的时间戳。"""
    return datetime.now(timezone.utc)


def create_access_token(
    user_id: str,
    provider: str,
    scopes: list[str] | None = None,
    email: str = "",
    name: str = "",
    roles: list[str] | None = None,
    ttl_minutes: int | None = None,
) -> str:
    """创建 JWT 访问令牌。

    默认有效期 15 分钟，过期后需使用刷新令牌获取新令牌。
    Token payload 包含：
    - sub (subject): 用户 ID
    - provider: 登录提供商
    - email, name: 用户信息
    - scopes: OAuth 作用域
    - roles: 用户角色
    - type: 固定 "access"
    - jti: 令牌唯一 ID（用于撤销）
    - iat / exp: 签发时间/过期时间

    Args:
        user_id: 用户唯一 ID。
        provider: OAuth 提供商（如 "github"）。
        scopes: OAuth 作用域列表。
        email: 用户邮箱。
        name: 用户显示名称。
        roles: 用户角色列表。
        ttl_minutes: 自定义有效期（分钟），默认 15 分钟。

    Returns:
        签名的 JWT 字符串。
    """
    now = _now()
    ttl = ttl_minutes or ACCESS_TOKEN_EXPIRE_MINUTES  # 默认 15 分钟
    payload = {
        "sub": user_id,                               # JWT 标准：主体标识
        "provider": provider,                          # 自定义：登录提供商
        "scopes": scopes or [],                        # 自定义：OAuth 作用域
        "email": email,                                # 自定义：邮箱
        "name": name,                                  # 自定义：名称
        "roles": roles or [],                          # 自定义：角色
        "type": "access",                              # 自定义：令牌类型
        "jti": uuid.uuid4().hex[:16],                 # JWT 标准：令牌唯一 ID
        "iat": now,                                   # JWT 标准：签发时间
        "exp": now + timedelta(minutes=ttl),          # JWT 标准：过期时间
    }
    return pyjwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def create_refresh_token(
    user_id: str,
    provider: str,
    access_jti: str,
    ttl_days: int | None = None,
) -> str:
    """创建 JWT 刷新令牌。

    刷新令牌有效期长于访问令牌（默认 7 天），用于无感续期。
    刷新令牌包含关联的访问令牌 JTI，用于撤销追踪。

    Args:
        user_id: 用户 ID。
        provider: OAuth 提供商。
        access_jti: 与之关联的访问令牌 JTI。
        ttl_days: 自定义有效期（天），默认 7 天。

    Returns:
        签名的 JWT 刷新令牌字符串。
    """
    now = _now()
    ttl = ttl_days or REFRESH_TOKEN_EXPIRE_DAYS
    payload = {
        "sub": user_id,
        "provider": provider,
        "type": "refresh",                             # 令牌类型：刷新令牌
        "access_jti": access_jti,                      # 关联的访问令牌 JTI
        "jti": uuid.uuid4().hex[:16],
        "iat": now,
        "exp": now + timedelta(days=ttl),
    }
    return pyjwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def verify_token(token: str) -> dict[str, Any]:
    """验证并解码 JWT 令牌。

    验证步骤：
    1. 检查签名是否有效（防止篡改）
    2. 检查是否过期（exp 字段）
    3. 检查是否存在 sub 字段

    Args:
        token: JWT 令牌字符串。

    Returns:
        解码后的 payload 字典。

    Raises:
        AuthError: 令牌过期（expired_token）、无效、或解码失败时抛出。
    """
    try:
        payload = pyjwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if "sub" not in payload:
            raise AuthError("invalid_token", "Missing 'sub' in token")
        return payload
    except pyjwt.ExpiredSignatureError:
        raise AuthError("expired_token", "Token has expired", 401)
    except pyjwt.InvalidTokenError as e:
        raise AuthError("invalid_token", str(e), 401)


def decode_token(token: str) -> dict[str, Any]:
    """解码 JWT 令牌但不验证 —— 用于提取 payload 信息。

    警告：此方法不验证签名，仅用于提取非敏感信息（如 user_id）。
    在受信上下文中使用（如从已验证的 access_token 中提取信息）。

    Args:
        token: JWT 令牌字符串。

    Returns:
        解码后的 payload 字典。

    Raises:
        AuthError: 解码失败时抛出。
    """
    try:
        return pyjwt.decode(token, options={"verify_signature": False})  # 跳过签名验证
    except Exception as e:
        raise AuthError("invalid_token", str(e), 401)


def extract_bearer_token(authorization_header: str) -> str:
    """从 HTTP Authorization 头中提取 Bearer 令牌。

    支持 "Bearer <token>" 格式。
    如果头值为 "<token>"（无 Bearer 前缀），则直接返回。

    Args:
        authorization_header: Authorization 头的值。

    Returns:
        提取出的令牌字符串。

    Raises:
        AuthError: 格式错误时抛出。
    """
    if not authorization_header:
        raise AuthError("missing_token", "Authorization header is empty")
    if authorization_header.startswith("Bearer "):
        return authorization_header[7:]  # 去掉 "Bearer " 前缀（7 个字符）
    # 允许直接传递 token（非标准但有兼容性）
    return authorization_header