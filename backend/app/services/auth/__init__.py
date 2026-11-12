"""Authentication provider factory."""
from __future__ import annotations

from typing import Optional

from app.config.settings import get_settings

from .base import AuthProvider, RegistrationResult, TokenDispatch, TokenPair

_provider: Optional[AuthProvider] = None


def get_auth_provider() -> AuthProvider:
    global _provider
    if _provider is None:
        name = get_settings().auth_provider.lower()
        if name == "supabase":
            from .supabase import SupabaseAuthProvider

            _provider = SupabaseAuthProvider()
        elif name == "local":
            from .local import LocalAuthProvider

            _provider = LocalAuthProvider()
        else:
            raise RuntimeError(f"Unknown AUTH_PROVIDER '{name}' (expected 'local' or 'supabase')")
    return _provider


def set_auth_provider(provider: Optional[AuthProvider]) -> None:
    """Override the provider (tests)."""
    global _provider
    _provider = provider


__all__ = ["AuthProvider", "RegistrationResult", "TokenDispatch", "TokenPair", "get_auth_provider",
           "set_auth_provider"]
