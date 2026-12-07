"""Tests for the synthetic court and GST portals."""

from __future__ import annotations

import re

from mock_portal.security import reset_state, store

CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')


def _csrf(html: str) -> str:
    match = CSRF_RE.search(html)
    assert match, "CSRF token was not present in the HTML"
    return match.group(1)


def _login(portal_client) -> dict:
    page = portal_client.get("/login")
    assert page.status_code == 200
    csrf = _csrf(page.text)
    login = portal_client.post(
        "/login",
        data={
            "username": "advocate",
            "password": "bridgepass123",
            "csrf_token": csrf,
        },
    )
    assert login.status_code == 200
    assert "Development-only fixed OTP" in login.text
    otp_csrf = _csrf(login.text)
    verified = portal_client.post(
        "/otp", data={"otp": "246810", "csrf_token": otp_csrf}
    )
    assert verified.status_code == 200
    session = portal_client.get("/api/session")
    assert session.status_code == 200
    return session.json()


def test_login_page_sets_cookie_and_csrf(portal_client):
    response = portal_client.get("/login")
    assert response.status_code == 200
    assert "Synthetic Court Portal" in response.text
    assert CSRF_RE.search(response.text)
    assert portal_client.cookies.get("mock_session")


def test_login_rejects_missing_csrf(portal_client):
    portal_client.get("/login")
    response = portal_client.post(
        "/login", data={"username": "advocate", "password": "bridgepass123"}
    )
    assert response.status_code == 403
    assert "CSRF" in response.text


def test_login_rejects_bad_credentials(portal_client):
    page = portal_client.get("/login")
    response = portal_client.post(
        "/login",
        data={
            "username": "advocate",
            "password": "wrong-password",
            "csrf_token": _csrf(page.text),
        },
    )
    assert response.status_code == 401
    assert "Invalid synthetic portal credentials" in response.text


def test_cookie_session_csrf_and_protected_endpoints(portal_client):
    session = _login(portal_client)
    assert session["authenticated"] is True
    csrf = session["csrf_token"]

    search = portal_client.get(
        "/api/cases/search", params={"query": "meridian", "page": 1, "page_size": 5}
    )
    assert search.status_code == 200
    payload = search.json()
    assert payload["total"] >= 1
    assert payload["cases"][0]["case_id"].startswith("DLHC") or payload["cases"][0]["case_id"].startswith("DLDC")

    case = portal_client.get("/api/cases/DLHC-2024-0001")
    assert case.status_code == 200
    assert case.json()["case_number"] == "CWP 1042/2024"

    hearings = portal_client.get("/api/cases/DLHC-2024-0001/hearings")
    assert hearings.status_code == 200
    assert len(hearings.json()["hearings"]) >= 1

    order = portal_client.get("/api/cases/DLHC-2024-0001/order.pdf")
    assert order.status_code == 200
    assert order.headers["content-type"].startswith("application/pdf")
    assert order.content.startswith(b"%PDF")

    missing_csrf = portal_client.post(
        "/api/cases/search", data={"query": "meridian", "page": 1}
    )
    assert missing_csrf.status_code == 403

    with_csrf = portal_client.post(
        "/api/cases/search",
        data={"query": "meridian", "page": 1},
        headers={"X-CSRF-Token": csrf},
    )
    assert with_csrf.status_code == 200


def test_unauthenticated_requests_are_401(portal_client):
    assert portal_client.get("/api/cases/search").status_code == 401
    assert portal_client.get("/api/cases/DLHC-2024-0001").status_code == 401
    assert portal_client.get("/api/cases/DLHC-2024-0001/hearings").status_code == 401
    assert portal_client.get("/api/cases/DLHC-2024-0001/order.pdf").status_code == 401
    assert portal_client.get("/api/session").status_code == 401


def test_unknown_case_is_404(portal_client):
    _login(portal_client)
    response = portal_client.get("/api/cases/UNKNOWN-9999")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "case_not_found"


def test_search_rate_limit_returns_429(portal_client):
    reset_state(rate_limit_max=3, rate_limit_window_seconds=60)
    _login(portal_client)
    for _ in range(3):
        assert portal_client.get("/api/cases/search").status_code == 200
    blocked = portal_client.get("/api/cases/search")
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After")


def test_expired_session_is_rejected(portal_client):
    _login(portal_client)
    sid = portal_client.cookies.get("mock_session")
    assert sid
    store.expire(sid)
    response = portal_client.get("/api/cases/search")
    assert response.status_code == 401


def test_gst_portal_token_and_returns(portal_client):
    bad = portal_client.post(
        "/gst/auth/token",
        json={"client_id": "wrong", "client_secret": "wrong"},
    )
    assert bad.status_code == 401

    token = portal_client.post(
        "/gst/auth/token",
        json={
            "client_id": "docketbridge-dev-client",
            "client_secret": "docketbridge-dev-secret",
        },
    )
    assert token.status_code == 200
    access_token = token.json()["access_token"]

    unauthorised = portal_client.get("/gst/api/returns/07AABCM1234F1Z5")
    assert unauthorised.status_code == 401

    record = portal_client.get(
        "/gst/api/returns/07AABCM1234F1Z5",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert record.status_code == 200
    assert record.json()["legal_name"].startswith("Meridian")

    missing = portal_client.get(
        "/gst/api/returns/00AAAAA0000A1Z0",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert missing.status_code == 404
