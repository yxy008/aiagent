"""Enterprise SSO authentication — OAuth2 / OIDC multi-provider.

Usage:
    from src.auth.handler import AuthHandler
    from src.auth.middleware import AuthMiddleware
    from src.auth.providers.oidc import OIDCProvider
    from src.auth.providers.google import GoogleProvider
    from src.auth.providers.github import GitHubProvider

    # Configure providers
    auth = AuthHandler()
    auth.register_provider("azure", OIDCProvider(
        client_id="...", client_secret="...",
        discovery_url="https://login.microsoftonline.com/{tenant}/v2.0/.well-known/openid-configuration",
    ))

    # Protect routes
    app.add_middleware(AuthMiddleware, auth_handler=auth)
"""

from src.auth.handler import AuthHandler
from src.auth.jwt import (
    create_access_token,
    create_refresh_token,
    verify_token,
    decode_token,
    extract_bearer_token,
)
from src.auth.middleware import AuthMiddleware, get_current_user, require_auth

__all__ = [
    "AuthHandler",
    "AuthMiddleware",
    "get_current_user",
    "require_auth",
    "create_access_token",
    "create_refresh_token",
    "verify_token",
    "decode_token",
    "extract_bearer_token",
]
