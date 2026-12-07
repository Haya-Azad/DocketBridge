"""Append-only SHA-256 hash chain over persisted verification evidence."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.endpoint import Evidence, utcnow
from app.models.ledger import EvidenceChain

ALGORITHM = "sha256"
GENESIS_HASH = "0" * 64


def canonical_json(value: Any) -> str:
    """Serialize *value* deterministically for hashing and fingerprinting."""

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=str,
    )


def normalize_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC so naive SQLite round-trips match."""

    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_evidence_payload(evidence: Evidence) -> dict[str, Any]:
    """Build the canonical payload hashed for a persisted Evidence row."""

    return {
        "evidence_id": evidence.id,
        "endpoint_id": evidence.endpoint_id,
        "provider": evidence.provider,
        "endpoint_name": evidence.endpoint_name,
        "status": evidence.status,
        "tested_at": normalize_utc(evidence.tested_at).isoformat(),
        "request_summary": evidence.request_summary,
        "response_summary": evidence.response_summary,
        "schema_validation": evidence.schema_validation,
        "evidence_ref": evidence.evidence_ref,
        "error_details": evidence.error_details,
    }


def compute_record_hash(previous_hash: str, evidence_payload: dict[str, Any]) -> str:
    """Compute SHA-256 over ``previous_hash + canonical_json(evidence_payload)``."""

    raw = f"{previous_hash}{canonical_json(evidence_payload)}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def compute_response_fingerprint(
    response_summary: dict[str, Any] | None,
) -> str | None:
    """Return a deterministic SHA-256 fingerprint of a redacted response summary."""

    if response_summary is None:
        return None
    return hashlib.sha256(canonical_json(response_summary).encode("utf-8")).hexdigest()


def append_evidence_to_chain(db: Session, evidence: Evidence) -> EvidenceChain:
    """Append a single persisted Evidence row to the hash chain and flush."""

    latest = db.execute(
        select(EvidenceChain).order_by(EvidenceChain.sequence.desc()).limit(1)
    ).scalar_one_or_none()
    next_sequence = (latest.sequence + 1) if latest is not None else 1
    previous_hash = latest.record_hash if latest is not None else GENESIS_HASH

    record_hash = compute_record_hash(previous_hash, build_evidence_payload(evidence))
    chain_row = EvidenceChain(
        evidence_id=evidence.id,
        sequence=next_sequence,
        algorithm=ALGORITHM,
        previous_hash=previous_hash,
        record_hash=record_hash,
        created_at=utcnow(),
    )
    db.add(chain_row)
    db.flush()
    return chain_row


def ensure_evidence_chain(db: Session) -> int:
    """Backfill chain rows for any existing evidence without one, ordered by id."""

    existing_ids_stmt = select(EvidenceChain.evidence_id)
    unhashed = list(
        db.execute(
            select(Evidence)
            .where(Evidence.id.not_in(existing_ids_stmt))
            .order_by(Evidence.id.asc())
        )
        .scalars()
        .all()
    )
    for evidence in unhashed:
        append_evidence_to_chain(db, evidence)
    return len(unhashed)


def verify_chain(db: Session) -> dict[str, Any]:
    """Recompute every hash in sequence order and report integrity status."""

    evidence_rows = list(
        db.execute(select(Evidence).order_by(Evidence.id.asc())).scalars().all()
    )
    evidence_by_id = {row.id: row for row in evidence_rows}

    chain_rows = list(
        db.execute(select(EvidenceChain).order_by(EvidenceChain.sequence.asc()))
        .scalars()
        .all()
    )

    chained_ids = {row.evidence_id for row in chain_rows}
    unhashed_count = sum(1 for eid in evidence_by_id if eid not in chained_ids)

    checked_count = 0
    broken_count = 0
    first_broken_evidence_id: int | None = None
    expected_prev = GENESIS_HASH
    expected_sequence = 1

    for chain_row in chain_rows:
        checked_count += 1
        evidence = evidence_by_id.get(chain_row.evidence_id)
        row_broken = False

        if chain_row.algorithm != ALGORITHM:
            row_broken = True
        if chain_row.sequence != expected_sequence:
            row_broken = True
        if chain_row.previous_hash != expected_prev:
            row_broken = True

        if evidence is None:
            row_broken = True
        else:
            recomputed = compute_record_hash(
                chain_row.previous_hash, build_evidence_payload(evidence)
            )
            if recomputed != chain_row.record_hash:
                row_broken = True

        if row_broken:
            broken_count += 1
            if first_broken_evidence_id is None:
                first_broken_evidence_id = chain_row.evidence_id

        expected_prev = chain_row.record_hash
        expected_sequence = chain_row.sequence + 1

    return {
        "ok": broken_count == 0 and unhashed_count == 0,
        "algorithm": ALGORITHM,
        "checked_count": checked_count,
        "unhashed_count": unhashed_count,
        "broken_count": broken_count,
        "first_broken_evidence_id": first_broken_evidence_id,
        "checked_at": utcnow().isoformat(),
    }
