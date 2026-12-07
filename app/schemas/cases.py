"""Legal case schemas returned by adapters."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CaseSearchRequest(BaseModel):
    query: str = ""
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=5, ge=1, le=20)


class Pagination(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int


class CaseSummary(BaseModel):
    case_id: str
    case_number: str
    title: str
    court: str
    case_type: str
    status: str
    filing_date: str
    next_hearing_date: str | None = None


class CaseSearchResponse(BaseModel):
    query: str
    cases: list[CaseSummary]
    pagination: Pagination
    provider: str = "court"
    generated_at: str


class Party(BaseModel):
    name: str
    role: str


class CaseOrder(BaseModel):
    order_id: str
    order_date: str
    title: str
    summary: str
    download_endpoint: str


class CaseDetail(BaseModel):
    case_id: str
    case_number: str
    title: str
    court: str
    jurisdiction: str
    case_type: str
    status: str
    filing_date: str
    judge: str | None = None
    next_hearing_date: str | None = None
    parties: list[Party]
    orders: list[CaseOrder]
    provider: str = "court"


class HearingRecord(BaseModel):
    hearing_id: str
    hearing_date: str
    purpose: str
    courtroom: str
    judge: str | None = None
    status: str


class HearingListResponse(BaseModel):
    case_id: str
    hearings: list[HearingRecord]
    provider: str = "court"


class GSTRecord(BaseModel):
    gstin: str
    legal_name: str
    trade_name: str | None = None
    state: str
    registration_status: str
    filing_periods: list[dict[str, Any]]


class GSTLookupResponse(BaseModel):
    record: GSTRecord
    provider: str = "gst"
