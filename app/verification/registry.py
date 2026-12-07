"""Verification endpoint registry definitions and idempotent seeding."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.endpoint import STATUS_PENDING_CAPTURE, Endpoint


@dataclass(frozen=True)
class EndpointSpec:
    provider: str
    name: str
    description: str
    method: str
    path: str
    expected_schema: dict[str, Any]
    implemented: bool = True


_LOGIN_SCHEMA = {
    "type": "object",
    "required": ["authenticated", "csrf_obtained"],
    "properties": {
        "authenticated": {"type": "boolean", "const": True},
        "csrf_obtained": {"type": "boolean", "const": True},
    },
}

_SEARCH_SCHEMA = {
    "type": "object",
    "required": ["cases", "pagination"],
    "properties": {
        "cases": {"type": "array", "minItems": 1},
        "pagination": {
            "type": "object",
            "required": ["page", "page_size", "total"],
        },
    },
}

_CASE_SCHEMA = {
    "type": "object",
    "required": ["case_id", "case_number", "title", "court", "parties"],
    "properties": {
        "case_id": {"type": "string", "minLength": 3},
        "case_number": {"type": "string", "minLength": 3},
        "title": {"type": "string", "minLength": 3},
        "court": {"type": "string", "minLength": 3},
        "parties": {"type": "array", "minItems": 1},
    },
}

_HEARINGS_SCHEMA = {
    "type": "object",
    "required": ["case_id", "hearings"],
    "properties": {
        "case_id": {"type": "string", "minLength": 3},
        "hearings": {"type": "array", "minItems": 1},
    },
}

_ORDER_SCHEMA = {
    "type": "object",
    "required": ["content_type", "pdf_magic", "size_bytes"],
    "properties": {
        "content_type": {"type": "string"},
        "pdf_magic": {"type": "boolean", "const": True},
        "size_bytes": {"type": "integer"},
    },
}

_CSRF_SCHEMA = {
    "type": "object",
    "required": ["status"],
    "properties": {"status": {"type": "integer", "const": 403}},
}

_GST_TOKEN_SCHEMA = {
    "type": "object",
    "required": ["authenticated", "token_obtained"],
    "properties": {
        "authenticated": {"type": "boolean", "const": True},
        "token_obtained": {"type": "boolean", "const": True},
    },
}

_GST_RETURNS_SCHEMA = {
    "type": "object",
    "required": ["gstin", "legal_name", "filing_periods"],
    "properties": {
        "gstin": {"type": "string", "minLength": 10},
        "legal_name": {"type": "string", "minLength": 3},
        "filing_periods": {"type": "array"},
    },
}


ENDPOINT_SPECS: list[EndpointSpec] = [
    EndpointSpec(
        provider="court",
        name="login",
        description="CSRF-protected password + development OTP login.",
        method="POST",
        path="/login",
        expected_schema=_LOGIN_SCHEMA,
    ),
    EndpointSpec(
        provider="court",
        name="case_search",
        description="Authenticated paginated case search.",
        method="GET",
        path="/api/cases/search",
        expected_schema=_SEARCH_SCHEMA,
    ),
    EndpointSpec(
        provider="court",
        name="case_detail",
        description="Authenticated case detail lookup.",
        method="GET",
        path="/api/cases/{case_id}",
        expected_schema=_CASE_SCHEMA,
    ),
    EndpointSpec(
        provider="court",
        name="hearings",
        description="Authenticated hearing-history lookup.",
        method="GET",
        path="/api/cases/{case_id}/hearings",
        expected_schema=_HEARINGS_SCHEMA,
    ),
    EndpointSpec(
        provider="court",
        name="order_pdf",
        description="Authenticated synthetic court-order PDF download.",
        method="GET",
        path="/api/cases/{case_id}/order.pdf",
        expected_schema=_ORDER_SCHEMA,
    ),
    EndpointSpec(
        provider="court",
        name="csrf_enforcement",
        description="Confirms that a CSRF-less state-changing request is rejected with 403.",
        method="POST",
        path="/api/cases/search",
        expected_schema=_CSRF_SCHEMA,
    ),
    EndpointSpec(
        provider="court",
        name="bulk_order_export",
        description="Bulk order export. No local implementation or captured response; must not be marked verified.",
        method="POST",
        path="/api/orders/export",
        expected_schema={},
        implemented=False,
    ),
    EndpointSpec(
        provider="gst",
        name="token",
        description="Synthetic GST bearer-token issuance.",
        method="POST",
        path="/gst/auth/token",
        expected_schema=_GST_TOKEN_SCHEMA,
    ),
    EndpointSpec(
        provider="gst",
        name="returns_lookup",
        description="Synthetic GST returns lookup by GSTIN.",
        method="GET",
        path="/gst/api/returns/{gstin}",
        expected_schema=_GST_RETURNS_SCHEMA,
    ),
    EndpointSpec(
        provider="gst",
        name="reconciliation_report",
        description="Reconciliation report. No local fixture or verifier; remains pending capture.",
        method="GET",
        path="/gst/api/reconciliation",
        expected_schema={},
        implemented=False,
    ),
]

SPECS_BY_KEY: dict[str, EndpointSpec] = {
    f"{spec.provider}.{spec.name}": spec for spec in ENDPOINT_SPECS
}


def seed_registry(db: Session) -> None:
    """Insert missing registry rows and refresh static metadata.

    Verification status, evidence references and timestamps are preserved on
    re-seeding so local state is not silently reset.
    """

    for spec in ENDPOINT_SPECS:
        existing = db.execute(
            select(Endpoint).where(
                Endpoint.provider == spec.provider, Endpoint.name == spec.name
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                Endpoint(
                    provider=spec.provider,
                    name=spec.name,
                    description=spec.description,
                    method=spec.method,
                    path=spec.path,
                    expected_schema=spec.expected_schema,
                    implemented=spec.implemented,
                    status=STATUS_PENDING_CAPTURE,
                )
            )
        else:
            existing.description = spec.description
            existing.method = spec.method
            existing.path = spec.path
            existing.expected_schema = spec.expected_schema
            existing.implemented = spec.implemented
            if not spec.implemented:
                existing.status = STATUS_PENDING_CAPTURE
    db.commit()
