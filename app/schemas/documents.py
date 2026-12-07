"""Legal document extraction schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ExtractedOrderFields(BaseModel):
    court_name: str | None = None
    case_number: str | None = None
    case_title: str | None = None
    party_names: list[str] | None = None
    parties: list[dict[str, str]] | None = None
    order_date: str | None = None
    hearing_date: str | None = None
    judge_name: str | None = None


class ExtractionResponse(BaseModel):
    filename: str
    size_bytes: int
    page_count: int
    fields: ExtractedOrderFields
    pending_verification: list[str]
    field_evidence: dict[str, str]
    warnings: list[str]
    ocr_supported: bool = False
    limitations: list[str]
    text_preview: str
    character_count: int
    metadata: dict[str, Any] = Field(default_factory=dict)
