"""HAR analysis with strict secret redaction.

The parser converts a browser-exported HAR file into a readable endpoint
inventory, a host grouping, repeat/failure detection and a safe replay hint.
Response bodies, cookie values, CSRF values, authorization headers and
credential-like payload fields are deliberately never included in the output.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from typing import Any
from urllib.parse import parse_qsl, urlparse

from app.security.redaction import (
    REDACTED,
    is_sensitive_field,
    is_sensitive_header,
    redact_dict,
    redact_headers,
    redact_query_params,
    redact_text,
    redact_url,
    safe_replay_headers,
)

_CSRF_HEADER_RE = re.compile(r"(?i)(csrf|xsrf)")


class HarParseError(ValueError):
    """Raised when a HAR payload is structurally invalid."""


def _header_map(headers: list[dict[str, Any]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for header in headers:
        if isinstance(header, dict) and header.get("name"):
            mapping[str(header["name"]).lower()] = str(header.get("value", ""))
    return mapping


def _cookie_names_from_header(value: str) -> list[str]:
    names: list[str] = []
    for part in (value or "").split(";"):
        if "=" in part:
            names.append(part.split("=", 1)[0].strip())
    return [name for name in names if name]


def _parse_query(url: str, query_string: Any) -> list[dict[str, str]]:
    if isinstance(query_string, list) and query_string:
        return [
            {"name": str(item.get("name", "")), "value": str(item.get("value", ""))}
            for item in query_string
            if isinstance(item, dict)
        ]
    parsed = urlparse(url)
    return [{"name": name, "value": value} for name, value in parse_qsl(parsed.query, keep_blank_values=True)]


def _summarise_payload(post_data: Any) -> tuple[dict[str, Any], int]:
    if not isinstance(post_data, dict):
        return {
            "type": "none",
            "mime_type": None,
            "field_names": [],
            "sensitive_fields": [],
            "preview": None,
        }, 0

    mime_type = str(post_data.get("mimeType", "") or "")
    lower_mime = mime_type.lower()
    text = str(post_data.get("text", "") or "")
    params = post_data.get("params")
    redactions = 0

    field_names: list[str] = []
    sensitive_fields: list[str] = []
    preview: str | None = None

    if isinstance(params, list) and params:
        for item in params:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("name", ""))
            if not name:
                continue
            field_names.append(name)
            if is_sensitive_field(name):
                sensitive_fields.append(name)
                redactions += 1

    if "json" in lower_mime:
        payload_type = "json"
        parsed: Any = None
        if text:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = None
        if isinstance(parsed, dict):
            field_names = sorted({*field_names, *[str(key) for key in parsed.keys()]})
            for key in parsed:
                if is_sensitive_field(str(key)):
                    sensitive_fields.append(str(key))
                    redactions += 1
            preview = json.dumps(redact_dict(parsed), default=str)[:800]
        elif text:
            preview = redact_text(text)[:800]
    elif "x-www-form-urlencoded" in lower_mime:
        payload_type = "form"
        pairs = parse_qsl(text, keep_blank_values=True) if text else []
        if not field_names:
            field_names = [name for name, _ in pairs]
        for name, _value in pairs:
            if is_sensitive_field(name):
                sensitive_fields.append(name)
                redactions += 1
        redacted_pairs = [
            (name, REDACTED if is_sensitive_field(name) else value) for name, value in pairs
        ]
        preview = "&".join(f"{name}={value}" for name, value in redacted_pairs)[:800]
    elif "multipart/form-data" in lower_mime:
        payload_type = "multipart"
        # HAR multipart bodies frequently omit structured params.  Infer field
        # names from the content-disposition lines when present, but never
        # include the body itself.
        for match in re.finditer(r'(?i)\bname="([^"]+)"', text):
            name = match.group(1)
            if name not in field_names:
                field_names.append(name)
            if is_sensitive_field(name):
                sensitive_fields.append(name)
                redactions += 1
        preview = f"[multipart body omitted; {len(field_names)} field(s)]"
    else:
        payload_type = "text" if text else "none"
        preview = redact_text(text)[:800] if text else None

    # Deduplicate while preserving order.
    seen: set[str] = set()
    deduped_fields = []
    for name in field_names:
        if name not in seen:
            seen.add(name)
            deduped_fields.append(name)
    seen_sensitive: set[str] = set()
    deduped_sensitive = []
    for name in sensitive_fields:
        if name not in seen_sensitive:
            seen_sensitive.add(name)
            deduped_sensitive.append(name)

    return {
        "type": payload_type,
        "mime_type": mime_type or None,
        "field_names": deduped_fields,
        "sensitive_fields": deduped_sensitive,
        "preview": preview,
    }, redactions


def _detect_resource_type(entry: dict[str, Any], header_map: dict[str, str]) -> tuple[str, bool]:
    declared = str(entry.get("_resourceType", "") or "").lower()
    if declared:
        return declared, declared in {"xhr", "fetch"}
    if header_map.get("x-requested-with"):
        return "xhr", True
    accept = header_map.get("accept", "").lower()
    if "application/json" in accept:
        return "xhr", True
    if header_map.get("sec-fetch-dest", "").lower() == "empty":
        return "fetch", True
    return declared or "other", False


def _timing(entry: dict[str, Any]) -> float | None:
    value = entry.get("time")
    if isinstance(value, (int, float)):
        return round(float(value), 3)
    timings = entry.get("timings")
    if isinstance(timings, dict):
        total = 0.0
        for key in ("blocked", "dns", "connect", "send", "wait", "receive", "ssl"):
            item = timings.get(key)
            if isinstance(item, (int, float)) and item > 0:
                total += float(item)
        if total:
            return round(total, 3)
    return None


def _analyse_entry(entry: dict[str, Any], index: int) -> tuple[dict[str, Any], int]:
    request = entry.get("request")
    response = entry.get("response") if isinstance(entry.get("response"), dict) else {}
    if not isinstance(request, dict):
        raise HarParseError(f"Entry {index} is missing a request object")
    url = str(request.get("url", "") or "")
    method = str(request.get("method", "") or "").upper()
    if not url or not method:
        raise HarParseError(f"Entry {index} is missing request.url or request.method")

    parsed_url = urlparse(url)
    if not parsed_url.scheme or not parsed_url.hostname:
        raise HarParseError(f"Entry {index} has an invalid request URL")

    host = parsed_url.hostname or "unknown"
    if parsed_url.port:
        host = f"{host}:{parsed_url.port}"
    path = parsed_url.path or "/"

    raw_headers = request.get("headers") if isinstance(request.get("headers"), list) else []
    clean_headers = [header for header in raw_headers if isinstance(header, dict)]
    header_map = _header_map(clean_headers)
    redactions = sum(1 for header in clean_headers if is_sensitive_header(str(header.get("name", ""))))

    cookie_names: list[str] = []
    raw_cookies = request.get("cookies") if isinstance(request.get("cookies"), list) else []
    for cookie in raw_cookies:
        if isinstance(cookie, dict) and cookie.get("name"):
            cookie_names.append(str(cookie["name"]))
            redactions += 1
    for name in _cookie_names_from_header(header_map.get("cookie", "")):
        if name not in cookie_names:
            cookie_names.append(name)
    redactions += max(0, len(cookie_names) - len(raw_cookies)) if cookie_names else 0

    csrf_header_names = [
        str(header.get("name"))
        for header in clean_headers
        if _CSRF_HEADER_RE.search(str(header.get("name", "")))
    ]
    redactions += len(csrf_header_names)

    raw_query = _parse_query(url, request.get("queryString"))
    query_parameters = redact_query_params(raw_query)
    redactions += sum(1 for item in raw_query if is_sensitive_field(str(item.get("name", ""))))

    payload, payload_redactions = _summarise_payload(request.get("postData"))
    redactions += payload_redactions

    resource_type, is_xhr = _detect_resource_type(entry, header_map)

    status = response.get("status", 0)
    try:
        status_int = int(status)
    except (TypeError, ValueError):
        status_int = 0

    content = response.get("content") if isinstance(response.get("content"), dict) else {}
    content_type = str(content.get("mimeType") or header_map.get("content-type") or "").split(";")[0].strip() or None
    size = content.get("size")
    if not isinstance(size, (int, float)):
        size = response.get("bodySize")
    if not isinstance(size, (int, float)):
        size = None

    error = entry.get("_error") or entry.get("error")
    error_text = redact_text(str(error))[:300] if error else None
    failed = status_int == 0 or status_int >= 400 or bool(error_text)

    response_summary = {
        "status": status_int,
        "content_type": content_type,
        "size_bytes": int(size) if size is not None else None,
        "failed": failed,
        "error": error_text,
    }

    replay_hint = {
        "method": method,
        "url": redact_url(url),
        "headers": safe_replay_headers(clean_headers),
        "query": query_parameters,
        "payload_type": payload["type"],
        "payload_field_names": payload["field_names"],
        "auth_required": bool(cookie_names or csrf_header_names or status_int in {401, 403}),
    }

    entry_analysis = {
        "index": index,
        "started_at": entry.get("startedDateTime"),
        "request": {
            "method": method,
            "url": redact_url(url),
            "host": host,
            "path": path,
            "headers": redact_headers(clean_headers),
            "cookie_names": cookie_names,
            "csrf_header_names": csrf_header_names,
            "query_parameters": query_parameters,
            "payload": payload,
            "resource_type": resource_type,
            "is_xhr_or_fetch": is_xhr,
        },
        "response": response_summary,
        "timing_ms": _timing(entry),
        "replay_hint": replay_hint,
    }
    return entry_analysis, redactions


def parse_har(raw: bytes | str | dict[str, Any], max_entries: int = 2000) -> dict[str, Any]:
    """Validate and analyse a HAR payload.

    Raises :class:`HarParseError` with a human-readable message for malformed
    top-level structures.  Individual unusable entries are skipped with a
    warning rather than failing the whole report.
    """

    if isinstance(raw, bytes):
        try:
            raw_text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HarParseError("HAR file is not valid UTF-8 text") from exc
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise HarParseError(
                f"HAR file contains invalid JSON: line {exc.lineno}, column {exc.colno}"
            ) from exc
    elif isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HarParseError(
                f"HAR file contains invalid JSON: line {exc.lineno}, column {exc.colno}"
            ) from exc
    elif isinstance(raw, dict):
        data = raw
    else:
        raise HarParseError("HAR input must be bytes, text or a dictionary")

    if not isinstance(data, dict):
        raise HarParseError("HAR root must be a JSON object")
    log = data.get("log")
    if not isinstance(log, dict):
        raise HarParseError("HAR is missing the required 'log' object")
    entries = log.get("entries")
    if not isinstance(entries, list):
        raise HarParseError("HAR 'log.entries' must be an array")

    warnings: list[str] = []
    if len(entries) > max_entries:
        warnings.append(
            f"HAR contained {len(entries)} entries; only the first {max_entries} were analysed."
        )
        entries = entries[:max_entries]
    if not entries:
        warnings.append("HAR contained no request entries.")

    analysed: list[dict[str, Any]] = []
    failed_requests: list[dict[str, Any]] = []
    total_redactions = 0

    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            warnings.append(f"Entry {index} was skipped because it is not an object.")
            continue
        try:
            item, redactions = _analyse_entry(entry, index)
        except HarParseError as exc:
            warnings.append(str(exc))
            continue
        analysed.append(item)
        total_redactions += redactions
        if item["response"]["failed"]:
            failed_requests.append(
                {
                    "index": index,
                    "method": item["request"]["method"],
                    "url": item["request"]["url"],
                    "status": item["response"]["status"],
                    "error": item["response"]["error"],
                }
            )

    host_groups: dict[str, dict[str, Any]] = {}
    inventory: dict[tuple[str, str, str], dict[str, Any]] = {}
    repeats: dict[tuple[str, str, str], int] = Counter()

    for item in analysed:
        request = item["request"]
        host = request["host"]
        method = request["method"]
        path = request["path"]
        status = item["response"]["status"]

        group = host_groups.setdefault(
            host,
            {
                "host": host,
                "request_count": 0,
                "xhr_fetch_count": 0,
                "methods": set(),
                "endpoints": set(),
                "status_counts": Counter(),
            },
        )
        group["request_count"] += 1
        group["xhr_fetch_count"] += int(request["is_xhr_or_fetch"])
        group["methods"].add(method)
        group["endpoints"].add(f"{method} {path}")
        group["status_counts"][str(status)] += 1

        key = (host, method, path)
        repeats[key] += 1
        row = inventory.get(key)
        if row is None:
            inventory[key] = {
                "host": host,
                "method": method,
                "path": path,
                "request_count": 1,
                "xhr_fetch_count": int(request["is_xhr_or_fetch"]),
                "status_codes": {status},
                "content_types": {item["response"]["content_type"]} if item["response"]["content_type"] else set(),
                "first_index": item["index"],
                "sample_url": request["url"],
            }
        else:
            row["request_count"] += 1
            row["xhr_fetch_count"] += int(request["is_xhr_or_fetch"])
            row["status_codes"].add(status)
            if item["response"]["content_type"]:
                row["content_types"].add(item["response"]["content_type"])

    serialised_hosts = []
    for group in sorted(host_groups.values(), key=lambda item: item["host"]):
        serialised_hosts.append(
            {
                "host": group["host"],
                "request_count": group["request_count"],
                "xhr_fetch_count": group["xhr_fetch_count"],
                "methods": sorted(group["methods"]),
                "endpoints": sorted(group["endpoints"]),
                "status_counts": dict(sorted(group["status_counts"].items())),
            }
        )

    serialised_inventory = []
    for row in sorted(inventory.values(), key=lambda item: (item["host"], item["path"], item["method"])):
        serialised_inventory.append(
            {
                "host": row["host"],
                "method": row["method"],
                "path": row["path"],
                "request_count": row["request_count"],
                "xhr_fetch_count": row["xhr_fetch_count"],
                "status_codes": sorted(row["status_codes"]),
                "content_types": sorted(content for content in row["content_types"] if content),
                "first_index": row["first_index"],
                "sample_url": row["sample_url"],
            }
        )

    repeated = [
        {"host": host, "method": method, "path": path, "count": count}
        for (host, method, path), count in repeats.items()
        if count > 1
    ]
    repeated.sort(key=lambda item: (-item["count"], item["host"], item["path"]))

    total_timing = round(sum(item["timing_ms"] or 0.0 for item in analysed), 3)
    summary = {
        "total_requests": len(analysed),
        "xhr_fetch_count": sum(1 for item in analysed if item["request"]["is_xhr_or_fetch"]),
        "host_count": len(host_groups),
        "failed_count": len(failed_requests),
        "repeated_endpoint_count": len(repeated),
        "inventory_endpoint_count": len(serialised_inventory),
        "total_timing_ms": total_timing,
    }

    return {
        "summary": summary,
        "hosts": serialised_hosts,
        "endpoint_inventory": serialised_inventory,
        "repeated_endpoints": repeated,
        "failed_requests": failed_requests,
        "entries": analysed,
        "warnings": warnings,
        "redactions_applied": total_redactions,
    }
