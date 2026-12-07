"""Tests for the SHA-256 evidence hash chain, integrity API, and audit bundle export."""

from __future__ import annotations

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models.endpoint import Endpoint, Evidence
from app.models.ledger import EvidenceChain
from app.services.evidence_chain import (
    GENESIS_HASH,
    build_evidence_payload,
    compute_record_hash,
)


def test_evidence_chain_integrity_after_run(client):
    initial = client.get("/api/verification/integrity")
    assert initial.status_code == 200
    assert initial.json()["ok"] is True
    assert initial.json()["checked_count"] == 0

    run_resp = client.post("/api/verification/run", json={})
    assert run_resp.status_code == 200

    integrity = client.get("/api/verification/integrity")
    assert integrity.status_code == 200
    payload = integrity.json()
    assert payload["ok"] is True
    assert payload["algorithm"] == "sha256"
    assert payload["checked_count"] == 8
    assert payload["unhashed_count"] == 0
    assert payload["broken_count"] == 0
    assert payload["first_broken_evidence_id"] is None

    with SessionLocal() as db:
        chain_rows = list(
            db.execute(select(EvidenceChain).order_by(EvidenceChain.sequence.asc()))
            .scalars()
            .all()
        )
        assert len(chain_rows) == 8
        assert chain_rows[0].sequence == 1
        assert chain_rows[0].previous_hash == GENESIS_HASH
        for idx in range(1, len(chain_rows)):
            assert chain_rows[idx].sequence == idx + 1
            assert chain_rows[idx].previous_hash == chain_rows[idx - 1].record_hash


def test_tampering_persisted_evidence_breaks_integrity(client):
    client.post("/api/verification/run", json={})

    with SessionLocal() as db:
        target_chain = db.execute(
            select(EvidenceChain).where(EvidenceChain.sequence == 3)
        ).scalar_one()
        target_evidence = db.get(Evidence, target_chain.evidence_id)
        assert target_evidence is not None
        tampered_id = target_evidence.id
        target_evidence.response_summary = {
            **target_evidence.response_summary,
            "tampered": True,
        }
        db.commit()

    integrity = client.get("/api/verification/integrity")
    assert integrity.status_code == 200
    payload = integrity.json()
    assert payload["ok"] is False
    assert payload["broken_count"] >= 1
    assert payload["first_broken_evidence_id"] == tampered_id


def test_unhashed_evidence_is_detected_and_backfilled_on_next_run(client):
    client.post("/api/verification/run", json={"provider": "gst"})

    with SessionLocal() as db:
        endpoint = db.execute(
            select(Endpoint).where(Endpoint.provider == "gst", Endpoint.name == "token")
        ).scalar_one()
        legacy = Evidence(
            endpoint_id=endpoint.id,
            provider="gst",
            endpoint_name="token",
            status="VERIFIED",
            request_summary={"method": "POST", "path": "/gst/auth/token"},
            response_summary={"status": 200, "token_obtained": True},
            schema_validation={"valid": True, "errors": []},
            evidence_ref="evidence://legacy",
        )
        db.add(legacy)
        db.commit()

    before = client.get("/api/verification/integrity").json()
    assert before["ok"] is False
    assert before["unhashed_count"] == 1

    client.post("/api/verification/run", json={"provider": "gst"})
    after = client.get("/api/verification/integrity").json()
    assert after["ok"] is True
    assert after["unhashed_count"] == 0
    assert after["broken_count"] == 0


def test_audit_export_bundle_and_secret_absence(client):
    run_id = client.post("/api/verification/run", json={}).json()["run_id"]

    export = client.get(f"/api/verification/runs/{run_id}/export")
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("application/json")
    disposition = export.headers.get("content-disposition", "")
    assert "attachment" in disposition
    assert f"docketbridge-verification-{run_id}.json" in disposition

    raw_text = export.text
    for secret in ("bridgepass123", "246810", "docketbridge-dev-secret", "Bearer "):
        assert secret not in raw_text

    bundle = export.json()
    assert bundle["bundle_version"] == "1.0"
    assert bundle["run"]["run_id"] == run_id
    assert len(bundle["items"]) == 10
    assert len(bundle["evidence"]) == 8
    assert bundle["integrity"]["ok"] is True

    # Independently verify each exported evidence hash against the exported chain.
    for ev in bundle["evidence"]:
        chain = ev["chain"]
        assert chain is not None
        assert chain["algorithm"] == "sha256"
        payload = {
            "evidence_id": ev["id"],
            "endpoint_id": ev["endpoint_id"],
            "provider": ev["provider"],
            "endpoint_name": ev["endpoint_name"],
            "status": ev["status"],
            "tested_at": ev["tested_at"],
            "request_summary": ev["request_summary"],
            "response_summary": ev["response_summary"],
            "schema_validation": ev["schema_validation"],
            "evidence_ref": ev["evidence_ref"],
            "error_details": ev["error_details"],
        }
        assert compute_record_hash(chain["previous_hash"], payload) == chain["record_hash"]

    missing = client.get("/api/verification/runs/missing-id/export")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "run_not_found"


def test_create_all_is_additive_and_preserves_existing_rows(client):
    client.post("/api/verification/run", json={"provider": "gst"})
    Base.metadata.create_all(bind=engine)
    runs = client.get("/api/verification/runs").json()
    assert runs["count"] == 1
    with SessionLocal() as db:
        ev = db.execute(select(Evidence).limit(1)).scalar_one()
        assert build_evidence_payload(ev)["evidence_id"] == ev.id
