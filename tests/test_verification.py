"""Verification state machine, schema validation and evidence tests."""

from __future__ import annotations

from app.adapters.base import AdapterAuthError
from app.config import settings
from app.database import SessionLocal
from app.verification.engine import VerificationService, classify_failure


def _by_name(report, provider: str) -> dict:
    return {endpoint.name: endpoint for endpoint in report.endpoints if endpoint.provider == provider}


def test_live_verification_marks_only_validated_endpoints_verified(client):
    response = client.post("/api/verification/run", json={})
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["summary"]["verified"] == 8
    assert report["summary"]["pending_capture"] == 2
    assert report["summary"]["failed"] == 0
    assert report["summary"]["auth_required"] == 0

    court = {item["name"]: item for item in report["endpoints"] if item["provider"] == "court"}
    gst = {item["name"]: item for item in report["endpoints"] if item["provider"] == "gst"}
    for name in ("login", "case_search", "case_detail", "hearings", "order_pdf", "csrf_enforcement"):
        assert court[name]["status"] == "VERIFIED"
        assert court[name]["evidence_ref"]
        assert court[name]["last_tested_at"]
    assert court["bulk_order_export"]["status"] == "PENDING_CAPTURE"
    assert gst["token"]["status"] == "VERIFIED"
    assert gst["returns_lookup"]["status"] == "VERIFIED"
    assert gst["reconciliation_report"]["status"] == "PENDING_CAPTURE"

    assert report["evidence"]
    for evidence in report["evidence"]:
        assert evidence["tested_at"]
        assert "schema_validation" in evidence


def test_unimplemented_endpoints_never_become_verified(client):
    client.post("/api/verification/run", json={"provider": "court"})
    report = client.get("/api/verification/report", params={"provider": "court"}).json()
    pending = [item for item in report["endpoints"] if item["name"] == "bulk_order_export"]
    assert pending and pending[0]["status"] == "PENDING_CAPTURE"


class _AuthFailingCourtAdapter:
    base_url = settings.mock_portal_url
    timeout = 5
    session = None

    def authenticate(self, force: bool = False):
        raise AdapterAuthError("Synthetic login rejected", code="invalid_credentials")

    def close(self):
        return None


class _BadSearchCourtAdapter:
    base_url = settings.mock_portal_url
    timeout = 5

    def authenticate(self, force: bool = False):
        return {"authenticated": True, "csrf_obtained": True}

    def search_cases(self, query: str = "", page: int = 1, page_size: int = 5):
        return {
            "query": query,
            "cases": [],
            "pagination": {"page": page, "page_size": page_size, "total": 0, "total_pages": 0},
        }

    def close(self):
        return None


def test_auth_failure_transitions_to_auth_required():
    with SessionLocal() as db:
        service = VerificationService(db, {"court": _AuthFailingCourtAdapter()})
        report = service.run(provider="court")
    court = _by_name(report, "court")
    assert court["login"].status == "AUTH_REQUIRED"
    assert court["case_search"].status == "AUTH_REQUIRED"
    assert court["csrf_enforcement"].status == "AUTH_REQUIRED"
    assert court["bulk_order_export"].status == "PENDING_CAPTURE"
    assert report.summary.auth_required == 6


def test_schema_validation_failure_transitions_to_failed():
    with SessionLocal() as db:
        service = VerificationService(db, {"court": _BadSearchCourtAdapter()})
        report = service.run(provider="court")
    court = _by_name(report, "court")
    assert court["login"].status == "VERIFIED"
    assert court["case_search"].status == "FAILED"
    assert "Schema validation failed" in (court["case_search"].error_details or "")


def test_classify_failure():
    assert classify_failure(AdapterAuthError("no")) == "AUTH_REQUIRED"
    assert classify_failure(ValueError("bad")) == "FAILED"


def test_report_before_any_run_is_pending(client):
    report = client.get("/api/verification/report").json()
    assert report["summary"]["verified"] == 0
    assert report["summary"]["pending_capture"] == report["summary"]["total"]
    assert report["evidence"] == []
