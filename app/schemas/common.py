"""Shared API schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class MessageResponse(BaseModel):
    message: str
    details: dict[str, Any] | None = None


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    database: str
    mock_portal: dict[str, Any]
    timestamp: str


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: Any
    category: str
    level: str
    message: str
    details: dict[str, Any] | None = None
    provider: str | None = None
    status: str | None = None


class ActivityListResponse(BaseModel):
    items: list[ActivityOut]
    count: int


class ProviderOut(BaseModel):
    name: str
    display_name: str
    description: str
    capabilities: list[str]
    configured: bool
    base_url: str
    endpoint_counts: dict[str, int] = Field(default_factory=dict)
    auth_state: str = "not_checked"


class ProviderListResponse(BaseModel):
    providers: list[ProviderOut]
    count: int
