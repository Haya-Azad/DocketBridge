"""Shared API dependencies and error translation."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.adapters.base import AdapterError, AdapterRateLimitError


def adapter_error_to_http(exc: AdapterError) -> HTTPException:
    headers: dict[str, str] | None = None
    if isinstance(exc, AdapterRateLimitError) and exc.retry_after:
        headers = {"Retry-After": str(exc.retry_after)}
    detail: dict[str, Any] = {
        "code": exc.code,
        "message": str(exc),
        "details": exc.details,
    }
    return HTTPException(status_code=exc.http_status, detail=detail, headers=headers)


def bad_request(code: str, message: str, details: Any | None = None) -> HTTPException:
    return HTTPException(
        status_code=400,
        detail={"code": code, "message": message, "details": details},
    )
