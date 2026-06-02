"""OAuth2/OIDC providers — Google, GitHub, generic OIDC."""

from src.auth.providers.base import OAuthProvider
from src.auth.providers.oidc import OIDCProvider
from src.auth.providers.google import GoogleProvider
from src.auth.providers.github import GitHubProvider

__all__ = ["OAuthProvider", "OIDCProvider", "GoogleProvider", "GitHubProvider"]
