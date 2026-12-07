"""Verification registry and report schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

VerificationStatus = Literal[
    "VERIFIED", "PENDING_CAPTURE", "AUTH_REQUIRED", "FAILED"
]


class EndpointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    name: str
    description: str
    method: str
    path: str
    expected_schema: dict[str, Any]
    status: VerificationStatus
    implemented: bool
    last_tested_at: Any | None = None
    last_result: dict[str, Any] | None = None
    evidence_ref: str | None = None
    error_details: str | None = None
    created_at: Any


class EndpointListResponse(BaseModel):
    items: list[EndpointOut]
    count: int


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    endpoint_id: int
    provider: str
    endpoint_name: str
    status: VerificationStatus
    tested_at: Any
    request_summary: dict[str, Any]
    response_summary: dict[str, Any]
    schema_validation: dict[str, Any]
    evidence_ref: str | None = None
    error_details: str | None = None


class VerificationSummary(BaseModel):
    total: int
    verified: int
    pending_capture: int
    auth_required: int
    failed: int


class VerificationReport(BaseModel):
    run_id: str | None = None
    generated_at: str
    summary: VerificationSummary
    providers: dict[str, VerificationSummary]
    endpoints: list[EndpointOut]
    evidence: list[EvidenceOut]
    notes: list[str] = Field(default_factory=list)


class VerificationRunRequest(BaseModel):
    provider: str | None = None


class VerificationRunSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: str
    started_at: str
    completed_at: str | None = None
    provider: str | None = None
    trigger: str = "manual"
    summary: VerificationSummary


class VerificationRunListResponse(BaseModel):
    items: list[VerificationRunSummaryOut]
    count: int


class VerificationRunItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    endpoint_id: int
    provider: str
    endpoint_name: str
    status: VerificationStatus
    previous_status: VerificationStatus | None = None
    changed: bool = False
    change_types: list[str] = Field(default_factory=list)
    response_fingerprint: str | None = None
    evidence_ref: str | None = None
    error_details: str | None = None


class VerificationRunDetailResponse(BaseModel):
    run: VerificationRunSummaryOut
    items: list[VerificationRunItemOut]
    evidence: list[EvidenceOut]


class DriftSummary(BaseModel):
    changed: int
    status_changes: int
    response_changes: int
    added: int
    removed: int


class DriftChangeOut(BaseModel):
    provider: str
    endpoint_name: str
    change_types: list[str]
    previous_status: VerificationStatus | None = None
    current_status: VerificationStatus | None = None
    previous_fingerprint: str | None = None
    current_fingerprint: str | None = None


class VerificationDiffResponse(BaseModel):
    run_id: str
    base_run_id: str | None = None
    generated_at: str
    summary: DriftSummary
    changes: list[DriftChangeOut]


class IntegrityResponse(BaseModel):
    ok: bool
    algorithm: str
    checked_count: int
    unhashed_count: int
    broken_count: int
    first_broken_evidence_id: int | None = None
    checked_at: str


class EvidenceChainLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sequence: int
    algorithm: str
    previous_hash: str
    record_hash: str


class AuditEvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    endpoint_id: int
    provider: str
    endpoint_name: str
    status: VerificationStatus
    tested_at: str
    request_summary: dict[str, Any]
    response_summary: dict[str, Any]
    schema_validation: dict[str, Any]
    evidence_ref: str | None = None
    error_details: str | None = None
    chain: EvidenceChainLinkOut | None = None


class VerificationAuditBundle(BaseModel):
    bundle_version: str = "1.0"
    generated_at: str
    run: VerificationRunSummaryOut
    items: list[VerificationRunItemOut]
    evidence: list[AuditEvidenceOut]
    integrity: IntegrityResponse
    notes: list[str] = Field(default_factory=list)
