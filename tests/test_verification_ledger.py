"""Tests for verification run ledger, response fingerprints, and drift detection."""

from __future__ import annotations

import re

from sqlalchemy import select

from app.adapters.base import AdapterAuthError
from app.config import settings
from app.database import SessionLocal
from app.models.ledger import VerificationRun, VerificationRunItem
from app.verification.engine import VerificationService

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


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


class _AuthFailingCourtAdapter:
    base_url = settings.mock_portal_url
    timeout = 5
    session = None

    def authenticate(self, force: bool = False):
        raise AdapterAuthError("Synthetic login rejected", code="invalid_credentials")

    def close(self):
        return None


def test_full_run_creates_ledger_items_and_fingerprints(client):
    response = client.post("/api/verification/run", json={})
    assert response.status_code == 200, response.text
    report = response.json()
    run_id = report["run_id"]
    assert run_id and len(run_id) == 32

    with SessionLocal() as db:
        runs = list(db.execute(select(VerificationRun)).scalars().all())
        assert len(runs) == 1
        run = runs[0]
        assert run.run_id == run_id
        assert run.provider is None
        assert run.trigger == "manual"
        assert run.completed_at is not None
        assert run.total == 10
        assert run.verified == 8
        assert run.pending_capture == 2
        assert run.auth_required == 0
        assert run.failed == 0

        items = list(
            db.execute(
                select(VerificationRunItem).where(VerificationRunItem.run_id == run_id)
            )
            .scalars()
            .all()
        )
        assert len(items) == 10

        verified = [item for item in items if item.status == "VERIFIED"]
        pending = [item for item in items if item.status == "PENDING_CAPTURE"]
        assert len(verified) == 8
        assert len(pending) == 2

        for item in verified:
            assert item.schema_valid is True
            assert item.evidence_id is not None
            assert item.response_fingerprint is not None
            assert _SHA256_RE.match(item.response_fingerprint)

        for item in pending:
            assert item.schema_valid is False
            assert item.evidence_id is None
            assert item.response_fingerprint is None


def test_runs_list_detail_and_error_cases(client):
    run_res = client.post("/api/verification/run", json={})
    assert run_res.status_code == 200
    run_id = run_res.json()["run_id"]

    runs_list = client.get("/api/verification/runs", params={"provider": "", "limit": 20})
    assert runs_list.status_code == 200
    payload = runs_list.json()
    assert payload["count"] == 1
    assert payload["items"][0]["run_id"] == run_id
    assert payload["items"][0]["summary"] == {
        "total": 10,
        "verified": 8,
        "pending_capture": 2,
        "auth_required": 0,
        "failed": 0,
    }

    detail = client.get(f"/api/verification/runs/{run_id}")
    assert detail.status_code == 200
    detail_json = detail.json()
    assert detail_json["run"]["run_id"] == run_id
    assert len(detail_json["items"]) == 10
    assert len(detail_json["evidence"]) == 8
    for item in detail_json["items"]:
        assert item["previous_status"] is None
        assert item["changed"] is False
        assert item["change_types"] == []

    missing_detail = client.get("/api/verification/runs/nonexistentrunid")
    assert missing_detail.status_code == 404
    assert missing_detail.json()["error"]["code"] == "run_not_found"

    missing_diff = client.get("/api/verification/runs/nonexistentrunid/diff")
    assert missing_diff.status_code == 404
    assert missing_diff.json()["error"]["code"] == "run_not_found"

    bad_provider = client.get("/api/verification/runs", params={"provider": "unknown"})
    assert bad_provider.status_code == 400
    assert bad_provider.json()["error"]["code"] == "invalid_provider"

    bad_limit = client.get("/api/verification/runs", params={"limit": 101})
    assert bad_limit.status_code == 422
    assert bad_limit.json()["error"]["code"] == "validation_error"


def test_second_full_run_produces_zero_drift_for_stable_responses(client):
    first = client.post("/api/verification/run", json={}).json()
    second = client.post("/api/verification/run", json={}).json()

    first_diff = client.get(f"/api/verification/runs/{first['run_id']}/diff")
    assert first_diff.status_code == 200
    assert first_diff.json()["base_run_id"] is None
    assert first_diff.json()["changes"] == []

    second_diff = client.get(f"/api/verification/runs/{second['run_id']}/diff")
    assert second_diff.status_code == 200
    diff_json = second_diff.json()
    assert diff_json["base_run_id"] == first["run_id"]
    assert diff_json["summary"] == {
        "changed": 0,
        "status_changes": 0,
        "response_changes": 0,
        "added": 0,
        "removed": 0,
    }
    assert diff_json["changes"] == []

    detail_one = client.get(f"/api/verification/runs/{first['run_id']}").json()
    detail_two = client.get(f"/api/verification/runs/{second['run_id']}").json()
    fp_one = {
        (item["provider"], item["endpoint_name"]): item["response_fingerprint"]
        for item in detail_one["items"]
    }
    fp_two = {
        (item["provider"], item["endpoint_name"]): item["response_fingerprint"]
        for item in detail_two["items"]
    }
    assert fp_one == fp_two


def test_provider_filtered_runs_compare_against_same_provider_scope(client):
    full_1 = client.post("/api/verification/run", json={}).json()["run_id"]
    court_1 = client.post("/api/verification/run", json={"provider": "court"}).json()["run_id"]
    full_2 = client.post("/api/verification/run", json={}).json()["run_id"]
    court_2 = client.post("/api/verification/run", json={"provider": "court"}).json()["run_id"]

    court_1_diff = client.get(f"/api/verification/runs/{court_1}/diff").json()
    assert court_1_diff["base_run_id"] is None

    full_2_diff = client.get(f"/api/verification/runs/{full_2}/diff").json()
    assert full_2_diff["base_run_id"] == full_1

    court_2_diff = client.get(f"/api/verification/runs/{court_2}/diff").json()
    assert court_2_diff["base_run_id"] == court_1

    court_runs = client.get("/api/verification/runs", params={"provider": "court"}).json()
    assert court_runs["count"] == 2
    assert {item["run_id"] for item in court_runs["items"]} == {court_1, court_2}


def test_drift_detects_status_and_response_changes(client):
    run1_id = client.post("/api/verification/run", json={"provider": "court"}).json()["run_id"]

    with SessionLocal() as db:
        service = VerificationService(db, {"court": _BadSearchCourtAdapter()})
        run2_report = service.run(provider="court")
    run2_id = run2_report.run_id
    assert run2_id is not None

    diff_status = client.get(f"/api/verification/runs/{run2_id}/diff").json()
    assert diff_status["base_run_id"] == run1_id
    assert diff_status["summary"]["status_changes"] >= 1
    by_name = {c["endpoint_name"]: c for c in diff_status["changes"]}
    assert "status_change" in by_name["case_search"]["change_types"]
    assert by_name["case_search"]["previous_status"] == "VERIFIED"
    assert by_name["case_search"]["current_status"] == "FAILED"

    run3_id = client.post("/api/verification/run", json={"provider": "court"}).json()["run_id"]
    run4_id = client.post("/api/verification/run", json={"provider": "court"}).json()["run_id"]

    with SessionLocal() as db:
        item = db.execute(
            select(VerificationRunItem).where(
                VerificationRunItem.run_id == run4_id,
                VerificationRunItem.endpoint_name == "login",
            )
        ).scalar_one()
        item.response_fingerprint = "f" * 64
        db.commit()

    diff_fp = client.get(f"/api/verification/runs/{run4_id}/diff").json()
    assert diff_fp["base_run_id"] == run3_id
    assert diff_fp["summary"]["response_changes"] == 1
    assert diff_fp["changes"][0]["endpoint_name"] == "login"
    assert diff_fp["changes"][0]["change_types"] == ["response_change"]
    assert diff_fp["changes"][0]["previous_status"] == "VERIFIED"
    assert diff_fp["changes"][0]["current_status"] == "VERIFIED"

    bad_base = client.get(
        f"/api/verification/runs/{run4_id}/diff", params={"base_run_id": "missing"}
    )
    assert bad_base.status_code == 404
    assert bad_base.json()["error"]["code"] == "run_not_found"


def test_auth_failure_records_run_items_without_fake_fingerprints(client):
    with SessionLocal() as db:
        service = VerificationService(db, {"court": _AuthFailingCourtAdapter()})
        report = service.run(provider="court")

    assert report.run_id is not None
    detail = client.get(f"/api/verification/runs/{report.run_id}").json()
    assert len(detail["items"]) == 7
    auth_items = [i for i in detail["items"] if i["status"] == "AUTH_REQUIRED"]
    assert len(auth_items) == 6
    for item in auth_items:
        assert item["response_fingerprint"] is None
        assert item["evidence_ref"] is not None
