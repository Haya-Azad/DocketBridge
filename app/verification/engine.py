"""Endpoint verification state machine and report builder.

State rules
===========

``PENDING_CAPTURE``
    No verifier exists, the endpoint is not implemented, or it has never been
    successfully tested.  Unknown endpoints can never leave this state.

``AUTH_REQUIRED``
    The live test failed because authentication/authorization was rejected.

``FAILED``
    The live test ran but failed for another reason (schema, transport,
    unexpected status, missing data).

``VERIFIED``
    A live request against the local synthetic portal succeeded *and* the
    normalized response passed the registered schema validation.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from uuid import uuid4

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import (
    AdapterAuthError,
    AdapterError,
    AdapterResponseError,
    AdapterUnavailableError,
    BaseAdapter,
)
from app.models.endpoint import (
    STATUS_AUTH_REQUIRED,
    STATUS_FAILED,
    STATUS_PENDING_CAPTURE,
    STATUS_VERIFIED,
    Endpoint,
    Evidence,
)
from app.models.ledger import VerificationRun, VerificationRunItem
from app.schemas.verification import (
    EndpointOut,
    EvidenceOut,
    VerificationReport,
    VerificationSummary,
)
from app.security.redaction import redact_dict, redact_text
from app.services.evidence_chain import (
    append_evidence_to_chain,
    compute_response_fingerprint,
    ensure_evidence_chain,
    normalize_utc,
)
from app.verification.registry import SPECS_BY_KEY
from app.verification.validator import validate_json_schema

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class VerifierResult:
    data: Any
    request: dict[str, Any] = field(default_factory=dict)
    response: dict[str, Any] = field(default_factory=dict)


Verifier = Callable[[dict[str, BaseAdapter]], VerifierResult]


def _first_case(adapters: dict[str, BaseAdapter]) -> dict[str, Any]:
    adapter = adapters["court"]
    adapter.authenticate()
    result = adapter.search_cases("", 1, 5)  # type: ignore[attr-defined]
    cases = result.get("cases") or []
    if not cases:
        raise AdapterResponseError("Synthetic court portal returned no cases", code="no_cases")
    return cases[0]


def verify_court_login(adapters: dict[str, BaseAdapter]) -> VerifierResult:
    result = adapters["court"].authenticate(force=True)
    return VerifierResult(
        data=result,
        request={
            "method": "POST",
            "path": "/login",
            "fields": ["username", "password", "csrf_token"],
            "body": "[REDACTED]",
            "note": "Credential values are never recorded.",
        },
        response={"status": 200, "stage": "password_and_otp_accepted"},
    )


def verify_court_search(adapters: dict[str, BaseAdapter]) -> VerifierResult:
    adapter = adapters["court"]
    adapter.authenticate()
    result = adapter.search_cases("", 1, 5)  # type: ignore[attr-defined]
    return VerifierResult(
        data=result,
        request={"method": "GET", "path": "/api/cases/search", "query": {"query": "", "page": 1, "page_size": 5}},
        response={"status": 200, "case_count": len(result.get("cases", []))},
    )


def verify_court_case_detail(adapters: dict[str, BaseAdapter]) -> VerifierResult:
    adapter = adapters["court"]
    summary = _first_case(adapters)
    case_id = summary["case_id"]
    case = adapter.get_case(case_id)  # type: ignore[attr-defined]
    return VerifierResult(
        data=case,
        request={"method": "GET", "path": f"/api/cases/{case_id}"},
        response={"status": 200, "case_id": case_id},
    )


def verify_court_hearings(adapters: dict[str, BaseAdapter]) -> VerifierResult:
    adapter = adapters["court"]
    summary = _first_case(adapters)
    case_id = summary["case_id"]
    hearings = adapter.get_hearings(case_id)  # type: ignore[attr-defined]
    return VerifierResult(
        data={"case_id": case_id, "hearings": hearings},
        request={"method": "GET", "path": f"/api/cases/{case_id}/hearings"},
        response={"status": 200, "hearing_count": len(hearings)},
    )


def verify_court_order_pdf(adapters: dict[str, BaseAdapter]) -> VerifierResult:
    adapter = adapters["court"]
    summary = _first_case(adapters)
    case = adapter.get_case(summary["case_id"])  # type: ignore[attr-defined]
    case_id = case["case_id"]
    document = adapter.download_order(case_id)  # type: ignore[attr-defined]
    return VerifierResult(
        data={
            "content_type": document["content_type"],
            "pdf_magic": document["content"].startswith(b"%PDF"),
            "size_bytes": document["size_bytes"],
        },
        request={"method": "GET", "path": f"/api/cases/{case_id}/order.pdf"},
        response={"status": 200, "size_bytes": document["size_bytes"]},
    )


def verify_court_csrf(adapters: dict[str, BaseAdapter]) -> VerifierResult:
    adapter = adapters["court"]
    adapter.authenticate()
    try:
        response = adapter.session.post(  # type: ignore[attr-defined]
            f"{adapter.base_url}/api/cases/search",
            data={"query": ""},
            timeout=adapter.timeout,
        )
    except requests.RequestException as exc:
        raise AdapterUnavailableError(
            "Synthetic court portal was unreachable during the CSRF check",
            details={"reason": exc.__class__.__name__},
        ) from exc
    if response.status_code != 403:
        raise AdapterResponseError(
            "The synthetic portal did not reject a CSRF-less state-changing request",
            code="csrf_not_enforced",
            details={"status": response.status_code},
        )
    return VerifierResult(
        data={"status": response.status_code},
        request={"method": "POST", "path": "/api/cases/search", "csrf_header": "omitted intentionally"},
        response={"status": response.status_code, "reason": "csrf_rejected"},
    )


def verify_gst_token(adapters: dict[str, BaseAdapter]) -> VerifierResult:
    result = adapters["gst"].authenticate(force=True)
    return VerifierResult(
        data=result,
        request={
            "method": "POST",
            "path": "/gst/auth/token",
            "fields": ["client_id", "client_secret"],
            "body": "[REDACTED]",
        },
        response={"status": 200, "token_obtained": True},
    )


def verify_gst_returns(adapters: dict[str, BaseAdapter]) -> VerifierResult:
    adapter = adapters["gst"]
    adapter.authenticate()
    listing = adapter.search_records("")  # type: ignore[attr-defined]
    records = listing.get("records") or []
    if not records:
        raise AdapterResponseError("Synthetic GST portal returned no records", code="no_records")
    record = adapter.get_record(records[0]["gstin"])  # type: ignore[attr-defined]
    return VerifierResult(
        data=record,
        request={"method": "GET", "path": f"/gst/api/returns/{record['gstin']}"},
        response={"status": 200, "gstin": record["gstin"]},
    )


VERIFIERS: dict[str, Verifier] = {
    "court.login": verify_court_login,
    "court.case_search": verify_court_search,
    "court.case_detail": verify_court_case_detail,
    "court.hearings": verify_court_hearings,
    "court.order_pdf": verify_court_order_pdf,
    "court.csrf_enforcement": verify_court_csrf,
    "gst.token": verify_gst_token,
    "gst.returns_lookup": verify_gst_returns,
}


def classify_failure(exc: BaseException) -> str:
    """Map an exception to the verification state machine."""

    if isinstance(exc, AdapterAuthError):
        return STATUS_AUTH_REQUIRED
    return STATUS_FAILED


class VerificationService:
    def __init__(self, db: Session, adapters: dict[str, BaseAdapter]) -> None:
        self.db = db
        self.adapters = adapters

    def _endpoints(self, provider: str | None) -> list[Endpoint]:
        stmt = select(Endpoint).order_by(Endpoint.provider, Endpoint.id)
        if provider:
            stmt = stmt.where(Endpoint.provider == provider)
        return list(self.db.execute(stmt).scalars().all())

    def _record_evidence(
        self,
        endpoint: Endpoint,
        status: str,
        request_summary: dict[str, Any],
        response_summary: dict[str, Any],
        schema_validation: dict[str, Any],
        error_details: str | None,
        *,
        commit: bool = True,
    ) -> Evidence:
        now = _utcnow()
        safe_error = redact_text(error_details) if error_details else None
        evidence = Evidence(
            endpoint_id=endpoint.id,
            provider=endpoint.provider,
            endpoint_name=endpoint.name,
            status=status,
            tested_at=now,
            request_summary=redact_dict(request_summary),
            response_summary=redact_dict(response_summary),
            schema_validation=redact_dict(schema_validation),
            error_details=safe_error,
        )
        self.db.add(evidence)
        self.db.flush()
        evidence.evidence_ref = f"evidence://{evidence.id}"
        append_evidence_to_chain(self.db, evidence)
        endpoint.last_tested_at = now
        endpoint.status = status
        endpoint.evidence_ref = evidence.evidence_ref
        endpoint.error_details = safe_error
        endpoint.last_result = {
            "outcome": status,
            "tested_at": now.isoformat(),
            "schema_validation": evidence.schema_validation,
            "error": safe_error,
        }
        self.db.flush()
        if commit:
            self.db.commit()
        return evidence

    def _mark_pending(
        self, endpoint: Endpoint, reason: str, *, commit: bool = True
    ) -> None:
        endpoint.status = STATUS_PENDING_CAPTURE
        endpoint.last_result = {
            "outcome": STATUS_PENDING_CAPTURE,
            "reason": reason,
        }
        endpoint.error_details = None
        self.db.flush()
        if commit:
            self.db.commit()

    def _next_run_started_at(self) -> datetime:
        now = _utcnow()
        latest = self.db.execute(
            select(VerificationRun.started_at)
            .order_by(VerificationRun.started_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if latest is not None:
            latest_utc = normalize_utc(latest)
            if now <= latest_utc:
                now = latest_utc + timedelta(microseconds=1)
        return now

    def run(self, provider: str | None = None) -> VerificationReport:
        endpoints = self._endpoints(provider)
        try:
            ensure_evidence_chain(self.db)
            run_row = VerificationRun(
                run_id=uuid4().hex,
                started_at=self._next_run_started_at(),
                provider=provider,
                trigger="manual",
            )
            self.db.add(run_row)
            self.db.flush()

            for endpoint in endpoints:
                key = f"{endpoint.provider}.{endpoint.name}"
                _ = SPECS_BY_KEY.get(key)
                verifier = VERIFIERS.get(key)
                if not endpoint.implemented or verifier is None:
                    self._mark_pending(
                        endpoint,
                        "No local verifier exists. Unknown or unimplemented endpoints remain PENDING_CAPTURE.",
                        commit=False,
                    )
                    self.db.add(
                        VerificationRunItem(
                            run_id=run_row.run_id,
                            endpoint_id=endpoint.id,
                            provider=endpoint.provider,
                            endpoint_name=endpoint.name,
                            status=STATUS_PENDING_CAPTURE,
                            schema_valid=False,
                            response_fingerprint=None,
                            evidence_id=None,
                            error_details=None,
                            created_at=_utcnow(),
                        )
                    )
                    self.db.flush()
                    continue

                evidence: Evidence
                fingerprint: str | None = None
                schema_valid = False
                try:
                    result = verifier(self.adapters)
                    schema_validation: dict[str, Any] = {"valid": True, "errors": []}
                    errors = validate_json_schema(
                        result.data, endpoint.expected_schema or {}
                    )
                    if errors:
                        schema_validation = {"valid": False, "errors": errors}
                        status = STATUS_FAILED
                        error_details: str | None = (
                            "Schema validation failed: " + "; ".join(errors)
                        )
                    else:
                        status = STATUS_VERIFIED
                        error_details = None
                        schema_valid = True
                    evidence = self._record_evidence(
                        endpoint,
                        status,
                        result.request,
                        result.response,
                        schema_validation,
                        error_details,
                        commit=False,
                    )
                    fingerprint = compute_response_fingerprint(
                        evidence.response_summary
                    )
                except AdapterAuthError as exc:
                    evidence = self._record_evidence(
                        endpoint,
                        STATUS_AUTH_REQUIRED,
                        {"method": endpoint.method, "path": endpoint.path},
                        {"error": str(exc), "code": exc.code},
                        {
                            "valid": False,
                            "evaluated": False,
                            "errors": ["authentication failed"],
                        },
                        str(exc),
                        commit=False,
                    )
                except AdapterUnavailableError as exc:
                    evidence = self._record_evidence(
                        endpoint,
                        STATUS_FAILED,
                        {"method": endpoint.method, "path": endpoint.path},
                        {"error": str(exc), "code": exc.code},
                        {
                            "valid": False,
                            "evaluated": False,
                            "errors": ["portal unavailable"],
                        },
                        str(exc),
                        commit=False,
                    )
                except AdapterError as exc:
                    evidence = self._record_evidence(
                        endpoint,
                        classify_failure(exc),
                        {"method": endpoint.method, "path": endpoint.path},
                        {"error": str(exc), "code": exc.code},
                        {"valid": False, "evaluated": False, "errors": [str(exc)]},
                        str(exc),
                        commit=False,
                    )
                except Exception as exc:  # pragma: no cover - defensive boundary
                    logger.exception("Unexpected verification failure for %s", key)
                    evidence = self._record_evidence(
                        endpoint,
                        STATUS_FAILED,
                        {"method": endpoint.method, "path": endpoint.path},
                        {"error": exc.__class__.__name__},
                        {
                            "valid": False,
                            "evaluated": False,
                            "errors": ["unexpected verifier error"],
                        },
                        f"{exc.__class__.__name__}: {exc}",
                        commit=False,
                    )

                self.db.add(
                    VerificationRunItem(
                        run_id=run_row.run_id,
                        endpoint_id=endpoint.id,
                        provider=endpoint.provider,
                        endpoint_name=endpoint.name,
                        status=evidence.status,
                        schema_valid=schema_valid,
                        response_fingerprint=fingerprint,
                        evidence_id=evidence.id,
                        error_details=evidence.error_details,
                        created_at=_utcnow(),
                    )
                )
                self.db.flush()

            run_row.total = len(endpoints)
            run_row.verified = sum(1 for row in endpoints if row.status == STATUS_VERIFIED)
            run_row.pending_capture = sum(
                1 for row in endpoints if row.status == STATUS_PENDING_CAPTURE
            )
            run_row.auth_required = sum(
                1 for row in endpoints if row.status == STATUS_AUTH_REQUIRED
            )
            run_row.failed = sum(1 for row in endpoints if row.status == STATUS_FAILED)
            run_row.completed_at = _utcnow()
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        return self.build_report(provider=provider, run_id=run_row.run_id)

    def build_report(
        self, provider: str | None = None, *, run_id: str | None = None
    ) -> VerificationReport:
        endpoints = self._endpoints(provider)
        evidence_stmt = select(Evidence).order_by(Evidence.tested_at.desc()).limit(200)
        if provider:
            evidence_stmt = evidence_stmt.where(Evidence.provider == provider)
        evidence_rows = list(self.db.execute(evidence_stmt).scalars().all())

        def summarise(rows: list[Endpoint]) -> VerificationSummary:
            return VerificationSummary(
                total=len(rows),
                verified=sum(1 for row in rows if row.status == STATUS_VERIFIED),
                pending_capture=sum(1 for row in rows if row.status == STATUS_PENDING_CAPTURE),
                auth_required=sum(1 for row in rows if row.status == STATUS_AUTH_REQUIRED),
                failed=sum(1 for row in rows if row.status == STATUS_FAILED),
            )

        providers = {
            name: summarise([row for row in endpoints if row.provider == name])
            for name in sorted({row.provider for row in endpoints})
        }

        return VerificationReport(
            run_id=run_id,
            generated_at=_utcnow().isoformat(),
            summary=summarise(endpoints),
            providers=providers,
            endpoints=[EndpointOut.model_validate(row) for row in endpoints],
            evidence=[EvidenceOut.model_validate(row) for row in evidence_rows],
            notes=[
                "VERIFIED requires a live successful request against the local synthetic portal plus schema validation.",
                "Unimplemented or unknown endpoints remain PENDING_CAPTURE and are never assigned invented values.",
                "Evidence summaries are redacted; passwords, cookies, CSRF tokens and bearer tokens are never stored.",
                "This report tests local fixtures only. No real government portal is contacted.",
            ],
        )
