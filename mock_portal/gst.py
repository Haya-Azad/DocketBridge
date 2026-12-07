"""Separate synthetic GST portal fixture mounted at ``/gst``.

The portal uses a simple bearer-token flow to demonstrate that the adapter
layer can support more than one authentication style.  All identities and
filings are fictional.
"""

from __future__ import annotations

import secrets
import threading
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel

from mock_portal.config import config
from mock_portal.data import GST_BY_GSTIN, GST_RECORDS

router = APIRouter(prefix="/gst", tags=["synthetic-gst"])

_tokens: dict[str, float] = {}
_lock = threading.Lock()
_TOKEN_TTL = 900


class TokenRequest(BaseModel):
    client_id: str
    client_secret: str


def _issue_token() -> dict[str, Any]:
    token = secrets.token_urlsafe(32)
    with _lock:
        _tokens[token] = time.time() + _TOKEN_TTL
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": _TOKEN_TTL,
        "scope": "gst.returns.read",
    }


def _validate_token(authorization: str | None) -> None:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail={"code": "auth_required", "message": "Bearer token required"},
        )
    token = authorization.split(" ", 1)[1].strip()
    with _lock:
        expiry = _tokens.get(token)
        if not expiry or expiry < time.time():
            _tokens.pop(token, None)
            raise HTTPException(
                status_code=401,
                detail={"code": "token_invalid", "message": "Bearer token invalid or expired"},
            )


@router.get("/health")
def gst_health() -> dict[str, Any]:
    return {"status": "ok", "service": "synthetic-gst-portal", "development_only": True}


@router.post("/auth/token")
def issue_token(payload: TokenRequest) -> dict[str, Any]:
    if not (
        secrets.compare_digest(payload.client_id, config.gst_client_id)
        and secrets.compare_digest(payload.client_secret, config.gst_client_secret)
    ):
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_client", "message": "Invalid synthetic GST client credentials"},
        )
    return _issue_token()


@router.get("/api/returns")
def list_returns(
    query: str = Query(default="", max_length=120),
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _validate_token(authorization)
    needle = query.strip().lower()
    records = [
        record
        for record in GST_RECORDS
        if not needle
        or needle in record.get("gstin", "").lower()
        or needle in record.get("legal_name", "").lower()
        or needle in (record.get("trade_name") or "").lower()
    ]
    return {
        "query": query,
        "records": records,
        "pagination": {"page": 1, "page_size": len(records), "total": len(records), "total_pages": 1},
    }


@router.get("/api/returns/{gstin}")
def get_returns(gstin: str, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    _validate_token(authorization)
    record = GST_BY_GSTIN.get(gstin.upper())
    if record is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "record_not_found", "message": f"No synthetic GST record for {gstin}"},
        )
    return record
