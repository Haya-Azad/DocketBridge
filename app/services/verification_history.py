"""Verification run history, drift detection, and audit bundle assembly."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.endpoint import Evidence, utcnow
from app.models.ledger import EvidenceChain, VerificationRun, VerificationRunItem
from app.services.evidence_chain import normalize_utc, verify_chain


def serialize_run(run: VerificationRun) -> dict[str, Any]:
    """Convert a VerificationRun ORM row into an API summary dictionary."""

    return {
        "run_id": run.run_id,
        "started_at": normalize_utc(run.started_at).isoformat(),
        "completed_at": (
            normalize_utc(run.completed_at).isoformat()
            if run.completed_at is not None
            else None
        ),
        "provider": run.provider,
        "trigger": run.trigger,
        "summary": {
            "total": run.total,
            "verified": run.verified,
            "pending_capture": run.pending_capture,
            "auth_required": run.auth_required,
            "failed": run.failed,
        },
    }


def list_runs(
    db: Session, provider: str | None = None, limit: int = 20
) -> list[VerificationRun]:
    """Return recent verification runs ordered newest-first."""

    stmt = select(VerificationRun).order_by(VerificationRun.started_at.desc()).limit(limit)
    if provider:
        stmt = stmt.where(VerificationRun.provider == provider)
    return list(db.execute(stmt).scalars().all())


def get_run(db: Session, run_id: str) -> VerificationRun | None:
    """Return a single verification run by ID, or None if not found."""

    return db.get(VerificationRun, run_id)


def get_run_items(db: Session, run_id: str) -> list[VerificationRunItem]:
    """Return all endpoint items recorded for a verification run."""

    stmt = (
        select(VerificationRunItem)
        .where(VerificationRunItem.run_id == run_id)
        .order_by(VerificationRunItem.provider, VerificationRunItem.endpoint_id)
    )
    return list(db.execute(stmt).scalars().all())


def previous_run(db: Session, run_id: str) -> VerificationRun | None:
    """Return the most recent earlier run with the same provider scope."""

    current = get_run(db, run_id)
    if current is None:
        return None

    stmt = select(VerificationRun).where(
        VerificationRun.run_id != current.run_id,
        VerificationRun.started_at < current.started_at,
    )
    if current.provider is None:
        stmt = stmt.where(VerificationRun.provider.is_(None))
    else:
        stmt = stmt.where(VerificationRun.provider == current.provider)

    stmt = stmt.order_by(VerificationRun.started_at.desc()).limit(1)
    return db.execute(stmt).scalar_one_or_none()


def _compare_item(
    prev: VerificationRunItem | None,
    curr: VerificationRunItem | None,
    *,
    has_base: bool,
) -> list[str]:
    if not has_base:
        return []
    if prev is None and curr is not None:
        return ["new"]
    if prev is not None and curr is None:
        return ["removed"]
    if prev is None or curr is None:
        return []
    if prev.status != curr.status:
        return ["status_change"]
    if prev.response_fingerprint != curr.response_fingerprint:
        return ["response_change"]
    return []


def build_diff(
    db: Session, run_id: str, base_run_id: str | None = None
) -> dict[str, Any]:
    """Compute drift between *run_id* and *base_run_id* (or previous same-scope run)."""

    base_run = (
        get_run(db, base_run_id)
        if base_run_id is not None
        else previous_run(db, run_id)
    )
    if base_run is None:
        return {
            "run_id": run_id,
            "base_run_id": None,
            "generated_at": utcnow().isoformat(),
            "summary": {
                "changed": 0,
                "status_changes": 0,
                "response_changes": 0,
                "added": 0,
                "removed": 0,
            },
            "changes": [],
        }

    current_items = {
        (item.provider, item.endpoint_name): item
        for item in get_run_items(db, run_id)
    }
    base_items = {
        (item.provider, item.endpoint_name): item
        for item in get_run_items(db, base_run.run_id)
    }

    changes: list[dict[str, Any]] = []
    status_changes = 0
    response_changes = 0
    added = 0
    removed = 0

    for provider, endpoint_name in sorted(set(current_items) | set(base_items)):
        prev = base_items.get((provider, endpoint_name))
        curr = current_items.get((provider, endpoint_name))
        change_types = _compare_item(prev, curr, has_base=True)
        if not change_types:
            continue
        if "status_change" in change_types:
            status_changes += 1
        if "response_change" in change_types:
            response_changes += 1
        if "new" in change_types:
            added += 1
        if "removed" in change_types:
            removed += 1

        changes.append(
            {
                "provider": provider,
                "endpoint_name": endpoint_name,
                "change_types": change_types,
                "previous_status": prev.status if prev else None,
                "current_status": curr.status if curr else None,
                "previous_fingerprint": prev.response_fingerprint if prev else None,
                "current_fingerprint": curr.response_fingerprint if curr else None,
            }
        )

    return {
        "run_id": run_id,
        "base_run_id": base_run.run_id,
        "generated_at": utcnow().isoformat(),
        "summary": {
            "changed": len(changes),
            "status_changes": status_changes,
            "response_changes": response_changes,
            "added": added,
            "removed": removed,
        },
        "changes": changes,
    }


def _load_run_evidence(
    db: Session, items: list[VerificationRunItem]
) -> list[Evidence]:
    evidence_ids = [item.evidence_id for item in items if item.evidence_id is not None]
    if not evidence_ids:
        return []
    return list(
        db.execute(
            select(Evidence)
            .where(Evidence.id.in_(evidence_ids))
            .order_by(Evidence.id.asc())
        )
        .scalars()
        .all()
    )


def build_run_detail(db: Session, run_id: str) -> dict[str, Any] | None:
    """Assemble full run metadata, items with drift flags, and evidence."""

    run = get_run(db, run_id)
    if run is None:
        return None

    items = get_run_items(db, run_id)
    prev = previous_run(db, run_id)
    prev_map = (
        {
            (item.provider, item.endpoint_name): item
            for item in get_run_items(db, prev.run_id)
        }
        if prev is not None
        else {}
    )

    serialized_items: list[dict[str, Any]] = []
    for item in items:
        prev_item = prev_map.get((item.provider, item.endpoint_name))
        change_types = _compare_item(prev_item, item, has_base=prev is not None)
        serialized_items.append(
            {
                "endpoint_id": item.endpoint_id,
                "provider": item.provider,
                "endpoint_name": item.endpoint_name,
                "status": item.status,
                "previous_status": prev_item.status if prev_item else None,
                "changed": bool(change_types),
                "change_types": change_types,
                "response_fingerprint": item.response_fingerprint,
                "evidence_ref": (
                    f"evidence://{item.evidence_id}"
                    if item.evidence_id is not None
                    else None
                ),
                "error_details": item.error_details,
            }
        )

    evidence_rows = _load_run_evidence(db, items)
    return {
        "run": serialize_run(run),
        "items": serialized_items,
        "evidence": evidence_rows,
    }


def build_audit_bundle(db: Session, run_id: str) -> dict[str, Any] | None:
    """Assemble a downloadable JSON audit bundle for *run_id*."""

    detail = build_run_detail(db, run_id)
    if detail is None:
        return None

    evidence_rows: list[Evidence] = detail["evidence"]
    evidence_ids = [ev.id for ev in evidence_rows]
    chain_by_evidence: dict[int, EvidenceChain] = {}
    if evidence_ids:
        chain_rows = list(
            db.execute(
                select(EvidenceChain).where(EvidenceChain.evidence_id.in_(evidence_ids))
            )
            .scalars()
            .all()
        )
        chain_by_evidence = {row.evidence_id: row for row in chain_rows}

    audit_evidence: list[dict[str, Any]] = []
    for ev in evidence_rows:
        chain_row = chain_by_evidence.get(ev.id)
        audit_evidence.append(
            {
                "id": ev.id,
                "endpoint_id": ev.endpoint_id,
                "provider": ev.provider,
                "endpoint_name": ev.endpoint_name,
                "status": ev.status,
                "tested_at": normalize_utc(ev.tested_at).isoformat(),
                "request_summary": ev.request_summary,
                "response_summary": ev.response_summary,
                "schema_validation": ev.schema_validation,
                "evidence_ref": ev.evidence_ref,
                "error_details": ev.error_details,
                "chain": (
                    {
                        "sequence": chain_row.sequence,
                        "algorithm": chain_row.algorithm,
                        "previous_hash": chain_row.previous_hash,
                        "record_hash": chain_row.record_hash,
                    }
                    if chain_row is not None
                    else None
                ),
            }
        )

    return {
        "bundle_version": "1.0",
        "generated_at": utcnow().isoformat(),
        "run": detail["run"],
        "items": detail["items"],
        "evidence": audit_evidence,
        "integrity": verify_chain(db),
        "notes": [
            "Evidence summaries are redacted; secrets are never included.",
            "This bundle covers synthetic local portal verification only.",
        ],
    }
