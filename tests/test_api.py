"""REST API, dashboard and error-shape tests."""

from __future__ import annotations


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "DocketBridge"
    assert payload["database"] == "ok"
    assert payload["mock_portal"]["court"]["reachable"] is True
    assert payload["mock_portal"]["gst"]["reachable"] is True


def test_providers_and_endpoints(client):
    providers = client.get("/api/providers")
    assert providers.status_code == 200
    payload = providers.json()
    assert payload["count"] == 2
    names = {provider["name"] for provider in payload["providers"]}
    assert names == {"court", "gst"}
    assert all(provider["configured"] for provider in payload["providers"])
    assert all("PENDING_CAPTURE" in provider["endpoint_counts"] for provider in payload["providers"])

    endpoints = client.get("/api/endpoints")
    assert endpoints.status_code == 200
    assert endpoints.json()["count"] == 10

    filtered = client.get("/api/endpoints", params={"provider": "court"})
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 7

    invalid = client.get("/api/endpoints", params={"status": "MADE_UP"})
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_status"

    one = client.get(f"/api/endpoints/{endpoints.json()['items'][0]['id']}")
    assert one.status_code == 200
    assert client.get("/api/endpoints/999999").status_code == 404


def test_cases_routes(client):
    search = client.post(
        "/api/cases/search", json={"query": "meridian", "page": 1, "page_size": 5}
    )
    assert search.status_code == 200, search.text
    payload = search.json()
    assert payload["provider"] == "court"
    assert payload["pagination"]["total"] >= 1
    case_id = payload["cases"][0]["case_id"]

    detail = client.get(f"/api/cases/{case_id}")
    assert detail.status_code == 200
    assert detail.json()["case_id"] == case_id

    hearings = client.get(f"/api/cases/{case_id}/hearings")
    assert hearings.status_code == 200
    assert hearings.json()["hearings"]

    order = client.get(f"/api/cases/{case_id}/order")
    assert order.status_code == 200
    assert order.content.startswith(b"%PDF")

    missing = client.get("/api/cases/UNKNOWN-9999")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_activity_and_openapi(client):
    activity = client.get("/api/activity", params={"limit": 20})
    assert activity.status_code == 200
    assert "items" in activity.json()

    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    for required in (
        "/health",
        "/api/providers",
        "/api/endpoints",
        "/api/endpoints/{endpoint_id}",
        "/api/har/analyse",
        "/api/replay",
        "/api/cases/search",
        "/api/cases/{case_id}",
        "/api/cases/{case_id}/hearings",
        "/api/documents/extract",
        "/api/verification/report",
        "/api/verification/run",
        "/api/verification/runs",
        "/api/verification/runs/{run_id}",
        "/api/verification/runs/{run_id}/diff",
        "/api/verification/runs/{run_id}/export",
        "/api/verification/integrity",
    ):
        assert required in paths


def test_dashboard_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "DocketBridge" in response.text
    assert "/static/js/app.js" in response.text
    assert client.get("/static/css/styles.css").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"


def test_request_validation_error_shape(client):
    response = client.post("/api/replay", json={"method": "TRACE", "url": "http://x"})
    assert response.status_code == 422
    payload = response.json()
    assert payload["error"]["code"] == "validation_error"
    assert isinstance(payload["error"]["details"], list)
