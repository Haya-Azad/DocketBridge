"""Request replay schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ReplayAuthConfig(BaseModel):
    strategy: Literal["none", "portal_login", "gst_token"] = "none"


class ReplayBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    type: Literal["none", "json", "form", "multipart"] = "none"
    json_data: dict[str, Any] | None = Field(default=None, alias="json")
    form: dict[str, Any] | None = None
    multipart: dict[str, Any] | None = None


class ReplayRequestIn(BaseModel):
    method: str = "GET"
    url: str
    headers: dict[str, str] = Field(default_factory=dict)
    body: ReplayBody = Field(default_factory=ReplayBody)
    auth: ReplayAuthConfig = Field(default_factory=ReplayAuthConfig)
    timeout_seconds: float | None = Field(default=None, gt=0, le=60)
    allow_redirects: bool = True

    @field_validator("method")
    @classmethod
    def _normalise_method(cls, value: str) -> str:
        method = value.upper().strip()
        allowed = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
        if method not in allowed:
            raise ValueError(f"method must be one of {sorted(allowed)}")
        return method


class ReplayRequestSummary(BaseModel):
    method: str
    url: str
    headers: dict[str, str]
    payload_type: str
    payload_field_names: list[str]
    auth_strategy: str


class ReplayResponseSummary(BaseModel):
    status: int
    status_text: str
    content_type: str | None = None
    size_bytes: int
    headers: dict[str, str]
    body_preview: str
    json_body: Any | None = None
    auth_failure: bool
    redirected: bool
    final_url: str
    elapsed_ms: float


class ReplayResponse(BaseModel):
    outcome: Literal["success", "auth_required", "redirect", "failed"]
    request: ReplayRequestSummary
    response: ReplayResponseSummary
    redirects: list[dict[str, Any]] = Field(default_factory=list)
