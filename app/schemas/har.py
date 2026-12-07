"""HAR analysis schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class HarHeader(BaseModel):
    name: str
    value: str


class HarCookie(BaseModel):
    name: str
    value: str = "[REDACTED]"


class HarQueryParam(BaseModel):
    name: str
    value: str


class HarPayloadSummary(BaseModel):
    type: str
    mime_type: str | None = None
    field_names: list[str] = Field(default_factory=list)
    sensitive_fields: list[str] = Field(default_factory=list)
    preview: str | None = None


class HarReplayHint(BaseModel):
    method: str
    url: str
    headers: dict[str, str] = Field(default_factory=dict)
    query: list[HarQueryParam] = Field(default_factory=list)
    payload_type: str
    payload_field_names: list[str] = Field(default_factory=list)
    auth_required: bool = False


class HarRequestSummary(BaseModel):
    method: str
    url: str
    host: str
    path: str
    headers: list[HarHeader]
    cookie_names: list[str]
    csrf_header_names: list[str]
    query_parameters: list[HarQueryParam]
    payload: HarPayloadSummary
    resource_type: str
    is_xhr_or_fetch: bool


class HarResponseSummary(BaseModel):
    status: int
    content_type: str | None = None
    size_bytes: int | None = None
    failed: bool
    error: str | None = None


class HarEntryAnalysis(BaseModel):
    index: int
    started_at: str | None = None
    request: HarRequestSummary
    response: HarResponseSummary
    timing_ms: float | None = None
    replay_hint: HarReplayHint


class HarHostGroup(BaseModel):
    host: str
    request_count: int
    xhr_fetch_count: int
    methods: list[str]
    endpoints: list[str]
    status_counts: dict[str, int]


class HarInventoryRow(BaseModel):
    host: str
    method: str
    path: str
    request_count: int
    xhr_fetch_count: int
    status_codes: list[int]
    content_types: list[str]
    first_index: int
    sample_url: str


class HarRepeatedEndpoint(BaseModel):
    host: str
    method: str
    path: str
    count: int


class HarFailedRequest(BaseModel):
    index: int
    method: str
    url: str
    status: int
    error: str | None = None


class HarSummary(BaseModel):
    total_requests: int
    xhr_fetch_count: int
    host_count: int
    failed_count: int
    repeated_endpoint_count: int
    inventory_endpoint_count: int
    total_timing_ms: float


class HarAnalysis(BaseModel):
    summary: HarSummary
    hosts: list[HarHostGroup]
    endpoint_inventory: list[HarInventoryRow]
    repeated_endpoints: list[HarRepeatedEndpoint]
    failed_requests: list[HarFailedRequest]
    entries: list[HarEntryAnalysis]
    warnings: list[str]
    redactions_applied: int


class HarAnalyseResponse(BaseModel):
    filename: str
    bytes_received: int
    analysis: HarAnalysis
