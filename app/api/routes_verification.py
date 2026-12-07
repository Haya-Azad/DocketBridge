"""Verification report and live-run routes."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.adapters.registry import build_adapters, close_adapters
from app.config import settings
from app.database import get_db
from app.schemas.verification import VerificationReport, VerificationRunRequest
from app.services.activity import record_activity
from app.verification.engine import VerificationService
from app.verification.registry import ENDPOINT_SPECS

router = APIRouter(prefix="/api", tags=["verification"])

_KNOWN_PROVIDERS = sorted({spec.provider for spec in ENDPOINT_SPECS})


@router.get("/verification/report", response_model=VerificationReport)
def verification_report(
    provider: str | None = Query(default=None), db: Session = Depends(get_db)
) -> VerificationReport:
    if provider and provider not in _KNOWN_PROVIDERS:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_provider",
                "message": f"provider must be one of {_KNOWN_PROVIDERS}",
            },
        )
    service = VerificationService(db, {})
    return service.build_report(provider=provider)


@router.post("/verification/run", response_model=VerificationReport)
def run_verification(
    payload: VerificationRunRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> VerificationReport:
    provider = payload.provider if payload else None
    if provider and provider not in _KNOWN_PROVIDERS:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_provider",
                "message": f"provider must be one of {_KNOWN_PROVIDERS}",
            },
        )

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
            "provider": provider or "all",
            "summary": report.summary.model_dump(),
            "providers": {name: summary.model_dump() for name, summary in report.providers.items()},
        },
        status="success" if report.summary.failed == 0 else "warning",
    )
    return report
