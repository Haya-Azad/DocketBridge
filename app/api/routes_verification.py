"""Verification report, ledger history, drift, integrity, and live-run routes."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.adapters.registry import build_adapters, close_adapters
from app.config import settings
from app.database import get_db
from app.schemas.verification import (
    EvidenceOut,
    IntegrityResponse,
    VerificationAuditBundle,
    VerificationDiffResponse,
    VerificationReport,
    VerificationRunDetailResponse,
    VerificationRunListResponse,
    VerificationRunRequest,
    VerificationRunSummaryOut,
)
from app.services.activity import record_activity
from app.services.evidence_chain import verify_chain
from app.services.verification_history import (
    build_audit_bundle,
    build_diff,
    build_run_detail,
    get_run,
    list_runs,
    serialize_run,
)
from app.verification.engine import VerificationService
from app.verification.registry import ENDPOINT_SPECS

router = APIRouter(prefix="/api", tags=["verification"])

_KNOWN_PROVIDERS = sorted({spec.provider for spec in ENDPOINT_SPECS})


def _validate_provider(provider: str | None) -> str | None:
    cleaned = provider.strip() if provider else None
    if cleaned and cleaned not in _KNOWN_PROVIDERS:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_provider",
                "message": f"provider must be one of {_KNOWN_PROVIDERS}",
            },
        )
    return cleaned


def _require_run(db: Session, run_id: str) -> None:
    if get_run(db, run_id) is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "run_not_found",
                "message": f"No verification run with id {run_id}",
            },
        )


@router.get("/verification/report", response_model=VerificationReport)
def verification_report(
    provider: str | None = Query(default=None), db: Session = Depends(get_db)
) -> VerificationReport:
    cleaned_provider = _validate_provider(provider)
    service = VerificationService(db, {})
    return service.build_report(provider=cleaned_provider)


@router.post("/verification/run", response_model=VerificationReport)
def run_verification(
    payload: VerificationRunRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> VerificationReport:
    provider = _validate_provider(payload.provider if payload else None)

    adapters = build_adapters(settings)
    try:
        service = VerificationService(db, adapters)
        report = service.run(provider=provider)
    finally:
        close_adapters(adapters)

    record_activity(
        db,
        "verification",
        "Ran endpoint verification",
        details={
            "run_id": report.run_id,
            "provider": provider or "all",
            "summary": report.summary.model_dump(),
            "providers": {
                name: summary.model_dump() for name, summary in report.providers.items()
            },
        },
        status="success" if report.summary.failed == 0 else "warning",
    )
    return report


@router.get("/verification/runs", response_model=VerificationRunListResponse)
def list_verification_runs(
    provider: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> VerificationRunListResponse:
    cleaned_provider = _validate_provider(provider)
    runs = list_runs(db, provider=cleaned_provider, limit=limit)
    items = [VerificationRunSummaryOut(**serialize_run(run)) for run in runs]
    return VerificationRunListResponse(items=items, count=len(items))


@router.get("/verification/runs/{run_id}", response_model=VerificationRunDetailResponse)
def get_verification_run(
    run_id: str, db: Session = Depends(get_db)
) -> VerificationRunDetailResponse:
    detail = build_run_detail(db, run_id)
    if detail is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "run_not_found",
                "message": f"No verification run with id {run_id}",
            },
        )
    return VerificationRunDetailResponse(
        run=VerificationRunSummaryOut(**detail["run"]),
        items=detail["items"],
        evidence=[EvidenceOut.model_validate(ev) for ev in detail["evidence"]],
    )


@router.get("/verification/runs/{run_id}/diff", response_model=VerificationDiffResponse)
def get_verification_run_diff(
    run_id: str,
    base_run_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> VerificationDiffResponse:
    _require_run(db, run_id)
    cleaned_base = base_run_id.strip() if base_run_id else None
    if cleaned_base is not None:
        _require_run(db, cleaned_base)
    diff = build_diff(db, run_id, base_run_id=cleaned_base)
    return VerificationDiffResponse(**diff)


@router.get("/verification/integrity", response_model=IntegrityResponse)
def verification_integrity(db: Session = Depends(get_db)) -> IntegrityResponse:
    return IntegrityResponse(**verify_chain(db))


@router.get("/verification/runs/{run_id}/export")
def export_verification_run(run_id: str, db: Session = Depends(get_db)) -> Response:
    bundle = build_audit_bundle(db, run_id)
    if bundle is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "run_not_found",
                "message": f"No verification run with id {run_id}",
            },
        )
    validated = VerificationAuditBundle(**bundle)
    return Response(
        content=validated.model_dump_json(indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="docketbridge-verification-{run_id}.json"',
            "Cache-Control": "no-store",
        },
    )
