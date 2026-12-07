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
    generated_at: str
    summary: VerificationSummary
    providers: dict[str, VerificationSummary]
    endpoints: list[EndpointOut]
    evidence: list[EvidenceOut]
    notes: list[str] = Field(default_factory=list)


class VerificationRunRequest(BaseModel):
    provider: str | None = None
