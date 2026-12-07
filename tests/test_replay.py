"""Request replay tests against the live local synthetic portal."""

from __future__ import annotations

import json

from app.config import settings


def _search_url() -> str:
    return f"{settings.mock_portal_url}/api/cases/search?query=meridian&page=1&page_size=5"


def test_replay_with_portal_login(client):
    response = client.post(
        "/api/replay",
        json={
            "method": "GET",
            "url": _search_url(),
            "headers": {"Accept": "application/json"},
            "auth": {"strategy": "portal_login"},
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["outcome"] == "success"
    assert payload["response"]["status"] == 200
    assert payload["response"]["json_body"]["total"] >= 1
    assert payload["request"]["auth_strategy"] == "portal_login"
    header_names = {name.lower() for name in payload["request"]["headers"]}
    assert "cookie" not in header_names
    assert "x-csrf-token" not in header_names
    assert "authorization" not in header_names


def test_replay_post_injects_csrf_for_state_changing_request(client):
    response = client.post(
        "/api/replay",
        json={
            "method": "POST",
            "url": f"{settings.mock_portal_url}/api/cases/search",
            "body": {"type": "form", "form": {"query": "meridian", "page": 1}},
            "auth": {"strategy": "portal_login"},
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["outcome"] == "success"
    assert payload["response"]["status"] == 200
    assert payload["response"]["json_body"]["total"] >= 1


def test_replay_without_auth_surfaces_auth_required(client):
    response = client.post(
        "/api/replay",
        json={"method": "GET", "url": _search_url()},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["outcome"] == "auth_required"
    assert payload["response"]["auth_failure"] is True
    assert payload["response"]["status"] == 401


def test_replay_rejects_external_hosts(client):
    response = client.post(
        "/api/replay",
        json={"method": "GET", "url": "https://example.com/not-allowed"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "replay_rejected"


def test_replay_rejects_credentials_in_url(client):
    response = client.post(
        "/api/replay",
        json={
            "method": "GET",
            "url": f"http://user:pass@127.0.0.1:{settings.mock_portal_url.rsplit(':', 1)[-1]}/api/cases/search",
        },
    )
    assert response.status_code == 400


def test_replay_gst_bearer_strategy(client):
    response = client.post(
        "/api/replay",
        json={
            "method": "GET",
            "url": f"{settings.gst_portal_url}/api/returns/07AABCM1234F1Z5",
            "auth": {"strategy": "gst_token"},
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["outcome"] == "success"
    assert payload["response"]["json_body"]["gstin"] == "07AABCM1234F1Z5"
    serialized = json.dumps(payload)
    assert "Bearer " not in serialized


def test_replay_response_never_contains_known_secrets(client):
    response = client.post(
        "/api/replay",
        json={"method": "GET", "url": _search_url(), "auth": {"strategy": "portal_login"}},
    )
    assert response.status_code == 200
    serialized = response.text
    assert "bridgepass123" not in serialized
    assert "246810" not in serialized
    assert "mock_session" not in serialized.lower()


def test_replay_validation_error_format(client):
    response = client.post(
        "/api/replay",
        json={"method": "TRACE", "url": _search_url()},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
