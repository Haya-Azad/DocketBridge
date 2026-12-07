"""Restricted HTTP request replay engine.

Safety properties:

* only hosts on the explicit allow-list may be contacted;
* redirects are followed manually and re-validated at every hop;
* cookies are held by a live ``requests.Session`` and are never rendered;
* CSRF values are injected into the outbound request but are never included
  in the response summary or logs;
* request/response summaries are redacted before returning.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

from app.adapters.base import AdapterError, BaseAdapter
from app.config import Settings
from app.schemas.replay import ReplayRequestIn
from app.security.redaction import (
    REDACTED,
    redact_dict,
    redact_text,
    redact_url,
    safe_replay_headers,
)

logger = logging.getLogger(__name__)

MAX_REDIRECTS = 5
_PREVIEW_LIMIT = 3000
_SAFE_RESPONSE_HEADERS = {
    "content-type",
    "content-length",
    "location",
    "retry-after",
    "x-request-id",
    "cache-control",
}


class ReplayValidationError(ValueError):
    """The replay request is invalid or targets a disallowed host."""


class ReplayTimeoutError(RuntimeError):
    """The replay request timed out."""


class ReplayConnectionError(RuntimeError):
    """The replay target could not be reached."""


def _normalise_host(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return f"{host}:{port}"


def validate_replay_url(url: str, settings: Settings) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ReplayValidationError("Replay URL must use http or https")
    if not parsed.hostname:
        raise ReplayValidationError("Replay URL must include a host")
    if parsed.username or parsed.password:
        raise ReplayValidationError("Replay URL must not embed credentials")
    host_key = _normalise_host(url)
    allowed = {item.lower() for item in settings.allowed_replay_host_set}
    if host_key not in allowed and parsed.hostname.lower() not in allowed:
        raise ReplayValidationError(
            f"Replay host {host_key} is not on the allow-list. "
            "Add it explicitly through DOCKETBRIDGE_ALLOWED_REPLAY_HOSTS if it is a trusted local fixture."
        )


def _payload_field_names(payload: ReplayRequestIn) -> list[str]:
    body = payload.body
    if body.type == "json" and isinstance(body.json_data, dict):
        return sorted(str(key) for key in body.json_data.keys())
    if body.type == "form" and isinstance(body.form, dict):
        return sorted(str(key) for key in body.form.keys())
    if body.type == "multipart" and isinstance(body.multipart, dict):
        return sorted(str(key) for key in body.multipart.keys())
    return []


def _build_request_body(payload: ReplayRequestIn) -> dict[str, Any]:
    body = payload.body
    if body.type == "json":
        return {"json": body.json_data or {}}
    if body.type == "form":
        return {"data": body.form or {}}
    if body.type == "multipart":
        files = {
            str(key): (None, str(value)) for key, value in (body.multipart or {}).items()
        }
        return {"files": files} if files else {}
    return {}


def _build_session(
    payload: ReplayRequestIn, adapters: dict[str, BaseAdapter]
) -> tuple[requests.Session, dict[str, str], bool]:
    """Return (session, extra headers, created_here)."""

    strategy = payload.auth.strategy
    if strategy == "none":
        session = requests.Session()
        session.trust_env = False
        return session, {}, True
    if strategy == "portal_login":
        adapter = adapters.get("court")
        if adapter is None:
            raise ReplayValidationError("Court adapter is not configured")
        auth = adapter.authenticate()
        session = getattr(adapter, "session")
        headers: dict[str, str] = {}
        csrf = getattr(adapter, "csrf_token", None)
        if csrf:
            headers["X-CSRF-Token"] = csrf
        return session, headers, False
    if strategy == "gst_token":
        adapter = adapters.get("gst")
        if adapter is None:
            raise ReplayValidationError("GST adapter is not configured")
        auth = adapter.authenticate()
        token = getattr(adapter, "_access_token", None)
        if not token:
            raise ReplayValidationError("GST adapter did not return a token")
        session = getattr(adapter, "session")
        return session, {"Authorization": f"Bearer {token}"}, False
    raise ReplayValidationError(f"Unsupported authentication strategy: {strategy}")


def _response_headers(response: requests.Response) -> dict[str, str]:
    output: dict[str, str] = {}
    for name, value in response.headers.items():
        if name.lower() in _SAFE_RESPONSE_HEADERS:
            output[name] = value
    return output


def _summarise_body(response: requests.Response) -> tuple[str, Any | None]:
    content_type = response.headers.get("Content-Type", "").lower()
    content = response.content
    if "application/json" in content_type:
        try:
            data = response.json()
        except ValueError:
            data = None
        if data is not None:
            redacted = redact_dict(data)
            text = json.dumps(redacted, indent=2, default=str)
            return text[:_PREVIEW_LIMIT], redacted
    if "text/" in content_type or "xml" in content_type or "html" in content_type:
        return redact_text(response.text)[:_PREVIEW_LIMIT], None
    if "pdf" in content_type:
        return f"[binary PDF content omitted; {len(content)} bytes]", None
    if content:
        return f"[binary content omitted; {len(content)} bytes]", None
    return "", None


def execute_replay(
    payload: ReplayRequestIn, settings: Settings, adapters: dict[str, BaseAdapter]
) -> dict[str, Any]:
    """Execute a replay request and return a fully redacted summary."""

    validate_replay_url(payload.url, settings)
    timeout = payload.timeout_seconds or settings.request_timeout_seconds
    session, auth_headers, created_here = _build_session(payload, adapters)

    send_headers = safe_replay_headers(payload.headers)
    send_headers.pop("Content-Type", None)
    send_headers.pop("content-type", None)
    send_headers.update(auth_headers)

    method = payload.method
    current_url = payload.url
    body_kwargs = _build_request_body(payload)
    redirects: list[dict[str, Any]] = []
    started = time.perf_counter()

    try:
        for _hop in range(MAX_REDIRECTS + 1):
            try:
                response = session.request(
                    method,
                    current_url,
                    headers=send_headers,
                    timeout=timeout,
                    allow_redirects=False,
                    **body_kwargs,
                )
            except requests.Timeout as exc:
                raise ReplayTimeoutError(
                    f"Replay request timed out after {timeout:g} seconds"
                ) from exc
            except requests.RequestException as exc:
                raise ReplayConnectionError(
                    f"Replay request failed: {exc.__class__.__name__}"
                ) from exc

            location = response.headers.get("Location")
            if payload.allow_redirects and response.status_code in {301, 302, 303, 307, 308} and location:
                next_url = urljoin(current_url, location)
                try:
                    validate_replay_url(next_url, settings)
                except ReplayValidationError as exc:
                    raise ReplayValidationError(
                        f"Redirect target was rejected by the allow-list: {exc}"
                    ) from exc
                redirects.append(
                    {
                        "status": response.status_code,
                        "from": redact_url(current_url),
                        "to": redact_url(next_url),
                    }
                )
                if response.status_code == 303 or (
                    response.status_code in {301, 302} and method == "POST"
                ):
                    method = "GET"
                    body_kwargs = {}
                current_url = next_url
                if len(redirects) >= MAX_REDIRECTS:
                    break
                continue
            break
        else:  # pragma: no cover - loop always breaks
            pass
    finally:
        if created_here:
            session.close()

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    body_preview, json_body = _summarise_body(response)
    status = response.status_code
    auth_failure = status in {401, 403}
    if auth_failure:
        outcome = "auth_required"
    elif 300 <= status < 400:
        outcome = "redirect"
    elif 200 <= status < 300:
        outcome = "success"
    else:
        outcome = "failed"

    summary = {
        "outcome": outcome,
        "request": {
            "method": payload.method,
            "url": redact_url(payload.url),
            "headers": safe_replay_headers(send_headers),
            "payload_type": payload.body.type,
            "payload_field_names": _payload_field_names(payload),
            "auth_strategy": payload.auth.strategy,
        },
        "response": {
            "status": status,
            "status_text": response.reason or "",
            "content_type": response.headers.get("Content-Type"),
            "size_bytes": len(response.content),
            "headers": _response_headers(response),
            "body_preview": body_preview,
            "json_body": json_body,
            "auth_failure": auth_failure,
            "redirected": bool(redirects),
            "final_url": redact_url(response.url),
            "elapsed_ms": elapsed_ms,
        },
        "redirects": redirects,
    }

    logger.info(
        "Replay %s %s -> %s (%s) strategy=%s",
        payload.method,
        redact_url(payload.url),
        status,
        outcome,
        payload.auth.strategy,
    )
    return summary
