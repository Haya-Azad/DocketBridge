"""Generate synthetic HAR and PDF fixtures locally.

Run from the repository root:

    python scripts/generate_samples.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.document_processing.sample_generator import write_sample_fixtures  # noqa: E402

HAR_DIR = ROOT / "fixtures" / "har"
PDF_DIR = ROOT / "fixtures" / "pdf"
BASE = "http://127.0.0.1:9000"

COOKIE_VALUE = "mock-session-SECRET-do-not-render-abc123"
CSRF_VALUE = "csrf-SECRET-do-not-render-9f8e7d"
PASSWORD_VALUE = "bridgepass123"
OTP_VALUE = "246810"


def _headers(cookie: bool = False, csrf: bool = False, content_type: str | None = None) -> list[dict[str, str]]:
    headers = [
        {"name": "Host", "value": "127.0.0.1:9000"},
        {"name": "User-Agent", "value": "Mozilla/5.0 (Synthetic DocketBridge Capture)"},
        {"name": "Accept", "value": "application/json, text/html;q=0.9"},
        {"name": "Accept-Language", "value": "en-GB,en;q=0.9"},
    ]
    if content_type:
        headers.append({"name": "Content-Type", "value": content_type})
    if cookie:
        headers.append({"name": "Cookie", "value": f"mock_session={COOKIE_VALUE}"})
    if csrf:
        headers.append({"name": "X-CSRF-Token", "value": CSRF_VALUE})
    return headers


def _entry(
    index: int,
    method: str,
    path: str,
    *,
    status: int = 200,
    mime: str = "application/json",
    resource_type: str = "xhr",
    request_headers: list[dict[str, str]] | None = None,
    query: list[dict[str, str]] | None = None,
    post_data: dict | None = None,
    request_cookies: list[dict[str, str]] | None = None,
    response_text: str | None = None,
    error: str | None = None,
) -> dict:
    url = f"{BASE}{path}"
    entry = {
        "_resourceType": resource_type,
        "startedDateTime": f"2026-01-0{1 + index // 8}T10:{10 + index:02d}:00.000Z",
        "time": round(40.0 + index * 7.5, 2),
        "request": {
            "method": method,
            "url": url,
            "httpVersion": "HTTP/1.1",
            "headers": request_headers if request_headers is not None else _headers(),
            "queryString": query or [],
            "cookies": request_cookies or [],
            "headersSize": -1,
            "bodySize": -1,
        },
        "response": {
            "status": status,
            "statusText": {200: "OK", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found", 429: "Too Many Requests"}.get(status, "Error"),
            "httpVersion": "HTTP/1.1",
            "headers": [
                {"name": "Content-Type", "value": mime},
                {"name": "Cache-Control", "value": "no-store"},
            ],
            "cookies": [],
            "content": {
                "size": len(response_text or "{}"),
                "mimeType": mime,
                **({"text": response_text} if response_text else {}),
            },
            "redirectURL": "",
            "headersSize": -1,
            "bodySize": len(response_text or "{}"),
        },
        "cache": {},
        "timings": {"send": 1.0, "wait": 30.0 + index, "receive": 5.0},
    }
    if post_data:
        entry["request"]["postData"] = post_data
    if error:
        entry["_error"] = error
    return entry


def build_har() -> dict:
    search_query = [
        {"name": "query", "value": "meridian"},
        {"name": "page", "value": "1"},
        {"name": "page_size", "value": "5"},
    ]
    entries = [
        _entry(
            0,
            "GET",
            "/login",
            mime="text/html",
            resource_type="document",
            response_text=f'<html><input type="hidden" name="csrf_token" value="{CSRF_VALUE}"></html>',
        ),
        _entry(
            1,
            "POST",
            "/login",
            resource_type="xhr",
            request_headers=_headers(cookie=True, content_type="application/x-www-form-urlencoded"),
            post_data={
                "mimeType": "application/x-www-form-urlencoded",
                "params": [
                    {"name": "username", "value": "advocate"},
                    {"name": "password", "value": PASSWORD_VALUE},
                    {"name": "csrf_token", "value": CSRF_VALUE},
                ],
                "text": f"username=advocate&password={PASSWORD_VALUE}&csrf_token={CSRF_VALUE}",
            },
            response_text="<html>OTP verification required</html>",
        ),
        _entry(
            2,
            "POST",
            "/otp",
            request_headers=_headers(cookie=True, content_type="application/x-www-form-urlencoded"),
            post_data={
                "mimeType": "application/x-www-form-urlencoded",
                "params": [
                    {"name": "otp", "value": OTP_VALUE},
                    {"name": "csrf_token", "value": CSRF_VALUE},
                ],
                "text": f"otp={OTP_VALUE}&csrf_token={CSRF_VALUE}",
            },
            response_text="<html>Authentication complete</html>",
        ),
        _entry(
            3,
            "GET",
            "/api/cases/search?query=meridian&page=1&page_size=5",
            query=search_query,
            request_headers=_headers(cookie=True),
            response_text='{"cases": [{"case_id": "DLHC-2024-0001"}]}',
        ),
        _entry(
            4,
            "GET",
            "/api/cases/search?query=meridian&page=1&page_size=5",
            query=search_query,
            request_headers=_headers(cookie=True),
            response_text='{"cases": [{"case_id": "DLHC-2024-0001"}]}',
        ),
        _entry(
            5,
            "POST",
            "/api/cases/search",
            request_headers=_headers(cookie=True, csrf=True, content_type="application/json"),
            post_data={
                "mimeType": "application/json",
                "text": json.dumps({"query": "meridian", "page": 1, "csrf_token": CSRF_VALUE}),
            },
            response_text='{"cases": [{"case_id": "DLHC-2024-0001"}]}',
        ),
        _entry(
            6,
            "GET",
            "/api/cases/DLHC-2024-0001",
            request_headers=_headers(cookie=True),
            response_text='{"case_id": "DLHC-2024-0001"}',
        ),
        _entry(
            7,
            "GET",
            "/api/cases/DLHC-2024-0001/hearings",
            request_headers=_headers(cookie=True),
            response_text='{"hearings": []}',
        ),
        _entry(
            8,
            "GET",
            "/api/cases/DLHC-2024-0001/order.pdf",
            mime="application/pdf",
            request_headers=_headers(cookie=True),
            response_text="%PDF-1.7 synthetic",
        ),
        _entry(
            9,
            "POST",
            "/api/documents/upload",
            request_headers=_headers(cookie=True, csrf=True, content_type="multipart/form-data; boundary=----synthetic"),
            post_data={
                "mimeType": "multipart/form-data; boundary=----synthetic",
                "params": [
                    {"name": "file", "value": "[binary omitted]"},
                    {"name": "case_id", "value": "DLHC-2024-0001"},
                    {"name": "csrf_token", "value": CSRF_VALUE},
                ],
                "text": '------synthetic\r\nContent-Disposition: form-data; name="file"; filename="order.pdf"\r\n\r\n[binary omitted]\r\n------synthetic--',
            },
            response_text='{"uploaded": true}',
        ),
        _entry(
            10,
            "GET",
            "/api/cases/UNKNOWN-9999",
            status=404,
            request_headers=_headers(cookie=True),
            response_text='{"error": "not found"}',
        ),
        _entry(
            11,
            "GET",
            "/api/cases/search?query=meridian&page=1&page_size=5",
            status=401,
            query=search_query,
            request_headers=_headers(),
            response_text='{"error": "auth required"}',
        ),
        _entry(
            12,
            "POST",
            "/api/cases/search",
            status=403,
            request_headers=_headers(cookie=True, content_type="application/json"),
            post_data={
                "mimeType": "application/json",
                "text": json.dumps({"query": "meridian", "page": 1}),
            },
            response_text='{"error": "csrf invalid"}',
        ),
        _entry(
            13,
            "GET",
            "/api/cases/search?query=meridian&page=1&page_size=5",
            status=429,
            query=search_query,
            request_headers=_headers(cookie=True),
            response_text='{"error": "rate limited"}',
        ),
    ]
    return {
        "log": {
            "version": "1.2",
            "creator": {"name": "DocketBridge Synthetic Capture", "version": "1.0"},
            "pages": [],
            "entries": entries,
            "comment": (
                "Synthetic HAR containing deliberately fake cookie, CSRF, password and OTP values. "
                "DocketBridge must redact every secret value in analysis output."
            ),
        }
    }


def main() -> None:
    HAR_DIR.mkdir(parents=True, exist_ok=True)
    har_path = HAR_DIR / "sample_portal_session.har"
    har_path.write_text(json.dumps(build_har(), indent=2), encoding="utf-8")
    written = write_sample_fixtures(PDF_DIR)
    print(f"Wrote {har_path}")
    for name, path in written.items():
        print(f"Wrote {name}: {path}")


if __name__ == "__main__":
    main()
