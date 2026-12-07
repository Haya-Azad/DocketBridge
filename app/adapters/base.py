"""Reusable provider adapter contract.

Adding a provider should mostly mean implementing this interface.  The replay,
verification, API and dashboard layers depend on the adapter contract rather
than on any portal-specific request code.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class AdapterError(Exception):
    """Base adapter error with a stable machine-readable code."""

    code = "adapter_error"
    http_status = 502

    def __init__(self, message: str, *, code: str | None = None, details: Any | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code
        self.details = details


class AdapterAuthError(AdapterError):
    code = "auth_required"
    http_status = 401


class AdapterNotFoundError(AdapterError):
    code = "not_found"
    http_status = 404


class AdapterRateLimitError(AdapterError):
    code = "rate_limited"
    http_status = 429

    def __init__(self, message: str, *, retry_after: int | None = None, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class AdapterUnavailableError(AdapterError):
    code = "portal_unavailable"
    http_status = 503


class AdapterResponseError(AdapterError):
    code = "unexpected_response"
    http_status = 502


class BaseAdapter(ABC):
    """Interface implemented by every provider adapter."""

    name: str = "base"
    display_name: str = "Base Adapter"
    description: str = ""
    capabilities: tuple[str, ...] = ()

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = dict(config)
        self._authenticated = False
        self.timeout = float(self.config.get("timeout", 15.0))

    @property
    def base_url(self) -> str:
        return str(self.config.get("base_url", "")).rstrip("/")

    @property
    def authenticated(self) -> bool:
        return self._authenticated

    @abstractmethod
    def authenticate(self, force: bool = False) -> dict[str, Any]:
        """Authenticate and return a redacted authentication summary."""

    @abstractmethod
    def health_check(self) -> dict[str, Any]:
        """Return a small provider health summary."""

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "display_name": self.display_name,
            "configured": bool(self.base_url),
            "authenticated": self._authenticated,
            "capabilities": list(self.capabilities),
        }

    def close(self) -> None:  # pragma: no cover - overridden where useful
        """Release network resources."""
