"""HAR parser and secret-redaction tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.har.parser import HarParseError, parse_har

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "fixtures" / "har" / "sample_portal_session.har"
MALFORMED = ROOT / "fixtures" / "har" / "malformed.har"

SECRETS = [
    "bridgepass123",
    "246810",
    "mock-session-SECRET-do-not-render-abc123",
    "csrf-SECRET-do-not-render-9f8e7d",
]


def _analysis() -> dict:
    return parse_har(SAMPLE.read_bytes())


def test_sample_har_summary_and_inventory():
    analysis = _analysis()
    summary = analysis["summary"]
    assert summary["total_requests"] == 14
    assert summary["host_count"] == 1
    assert summary["failed_count"] == 4
    assert summary["xhr_fetch_count"] == 13
    assert summary["repeated_endpoint_count"] >= 2
    assert analysis["hosts"][0]["host"] == "127.0.0.1:9000"
    assert any(row["path"] == "/api/cases/search" for row in analysis["endpoint_inventory"])
    assert any(item["path"] == "/api/cases/search" and item["count"] >= 3 for item in analysis["repeated_endpoints"])


def test_secrets_are_never_present_in_analysis_output():
    serialized = json.dumps(_analysis())
    for secret in SECRETS:
        assert secret not in serialized
    assert "[REDACTED]" in serialized


def test_cookie_and_csrf_values_are_redacted_but_names_preserved():
    analysis = _analysis()
    entries = analysis["entries"]
    login_post = entries[1]
    csrf_post = entries[5]
    assert "mock_session" in login_post["request"]["cookie_names"]
    assert "X-CSRF-Token" in csrf_post["request"]["csrf_header_names"]
    cookie_header = next(
        header for header in login_post["request"]["headers"] if header["name"].lower() == "cookie"
    )
    assert cookie_header["value"] == "[REDACTED]"
    csrf_header = next(
        header for header in csrf_post["request"]["headers"] if header["name"].lower() == "x-csrf-token"
    )
    assert csrf_header["value"] == "[REDACTED]"
    assert "password" in login_post["request"]["payload"]["sensitive_fields"]
    assert "password" in login_post["request"]["payload"]["field_names"]


def test_payload_previews_do_not_include_secret_values():
    analysis = _analysis()
    serialized = json.dumps(analysis)
    for secret in SECRETS:
        assert secret not in serialized


def test_multipart_field_names_are_detected_without_body_values():
    analysis = _analysis()
    upload = next(
        entry for entry in analysis["entries"] if entry["request"]["path"] == "/api/documents/upload"
    )
    assert upload["request"]["payload"]["type"] == "multipart"
    assert set(upload["request"]["payload"]["field_names"]) == {"file", "case_id", "csrf_token"}
    assert "csrf_token" in upload["request"]["payload"]["sensitive_fields"]


def test_failed_responses_are_detected():
    analysis = _analysis()
    statuses = {item["status"] for item in analysis["failed_requests"]}
    assert {401, 403, 404, 429}.issubset(statuses)


def test_malformed_har_raises_helpful_error():
    with pytest.raises(HarParseError) as excinfo:
        parse_har(MALFORMED.read_bytes())
    assert "log.entries" in str(excinfo.value)


def test_invalid_json_raises_helpful_error():
    with pytest.raises(HarParseError) as excinfo:
        parse_har(b"{not-json")
    assert "invalid JSON" in str(excinfo.value)


def test_har_api_upload_and_error_handling(client):
    response = client.post(
        "/api/har/analyse",
        files={"file": ("sample.har", SAMPLE.read_bytes(), "application/json")},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["filename"] == "sample.har"
    assert payload["analysis"]["summary"]["total_requests"] == 14
    serialized = response.text
    for secret in SECRETS:
        assert secret not in serialized

    malformed = client.post(
        "/api/har/analyse",
        files={"file": ("bad.har", MALFORMED.read_bytes(), "application/json")},
    )
    assert malformed.status_code == 422
    assert malformed.json()["error"]["code"] == "har_parse_error"
