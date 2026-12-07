"""Defence-in-depth secret redaction.

Network captures contain cookies, CSRF tokens, API keys and sometimes
passwords.  Nothing in DocketBridge should ever render, log or persist those
values.  These helpers are used by the HAR parser, replay engine, activity log
and logging filter.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

REDACTED = "[REDACTED]"

_SENSITIVE_HEADER_RE = re.compile(
    r"(?i)(cookie|set-cookie|authorization|proxy-authorization|"
    r"x-api-key|api-key|apikey|x-csrf|x-xsrf|csrf|xsrf|session|token)"
)
_SENSITIVE_FIELD_RE = re.compile(
    r"(?i)(pass(word)?|passwd|secret|token|csrf|xsrf|otp|api[_-]?key|"
    r"session|cookie|authorization|credential|client[_-]?secret)"
)

_HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "cookie",
    "set-cookie",
}


def is_sensitive_header(name: str) -> bool:
    """Return True when a header name commonly carries a credential."""

    return bool(_SENSITIVE_HEADER_RE.search(name or ""))


def is_sensitive_field(name: str) -> bool:
    """Return True when a form/JSON field name commonly carries a credential."""

    return bool(_SENSITIVE_FIELD_RE.search(name or ""))


def _redact_if_sensitive(name: str, value: Any) -> Any:
    if is_sensitive_field(name) or is_sensitive_header(name):
        return REDACTED
    return value


def redact_headers(headers: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Redact sensitive header values while preserving header names."""

    redacted: list[dict[str, str]] = []
    for header in headers or []:
        name = str(header.get("name", ""))
        value = str(header.get("value", ""))
        redacted.append(
            {
                "name": name,
                "value": REDACTED if is_sensitive_header(name) else value,
            }
        )
    return redacted


def redact_dict(value: Any) -> Any:
    """Recursively redact a JSON-compatible value."""

    if isinstance(value, dict):
        return {str(key): redact_dict(_redact_if_sensitive(str(key), item)) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_dict(item) for item in value]
    if isinstance(value, tuple):
        return [redact_dict(item) for item in value]
    return value


def redact_query_params(params: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Redact sensitive query parameter values and keep the names."""

    output: list[dict[str, str]] = []
    for param in params or []:
        name = str(param.get("name", param.get("key", "")))
        value = str(param.get("value", ""))
        output.append(
            {
                "name": name,
                "value": REDACTED if is_sensitive_field(name) else value,
            }
        )
    return output


def redact_url(url: str) -> str:
    """Return a URL with userinfo and sensitive query values removed."""

    try:
        parsed = urlparse(url)
    except ValueError:
        return REDACTED

    netloc = parsed.hostname or ""
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    safe_query = [
        (name, REDACTED if is_sensitive_field(name) else value)
        for name, value in query_pairs
    ]
    return urlunparse(
        (
            parsed.scheme,
            netloc,
            parsed.path,
            parsed.params,
            urlencode(safe_query, doseq=True),
            "",
        )
    )


def redact_text(text: str) -> str:
    """Redact common ``name=value`` secret patterns inside free-form text."""

    if not text:
        return text
    pattern = re.compile(
        r"(?i)\b(pass(word)?|passwd|secret|token|csrf|xsrf|otp|api[_-]?key|"
        r"session|cookie|authorization|client[_-]?secret)\b"
        r"(\s*[=:]\s*)([^\s,;&\"'}\]\)]+)"
    )
    return pattern.sub(lambda match: f"{match.group(1)}{match.group(3)}{REDACTED}", text)


def safe_replay_headers(headers: Mapping[str, str] | Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Build a header map safe to send/replay.

    Cookie, authorization, CSRF and hop-by-hop headers are dropped entirely.
    The replay engine can inject a live CSRF token from an authenticated
    session when required.
    """

    result: dict[str, str] = {}
    if isinstance(headers, Mapping):
        items = [{"name": key, "value": value} for key, value in headers.items()]
    else:
        items = list(headers or [])

    for header in items:
        name = str(header.get("name", "")).strip()
        value = str(header.get("value", ""))
        lower = name.lower()
        if not name or lower in _HOP_BY_HOP_HEADERS:
            continue
        if is_sensitive_header(name) or is_sensitive_field(name):
            continue
        result[name] = value
    return result


class RedactionFilter(logging.Filter):
    """Logging filter that removes inline credentials from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - defensive
            return True
        cleaned = redact_text(message)
        if cleaned != message:
            record.msg = cleaned
            record.args = ()
        return True
