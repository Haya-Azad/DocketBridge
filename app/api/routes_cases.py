"""Legal case search and retrieval routes backed by the court adapter."""

from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.adapters.base import AdapterError
from app.adapters.registry import build_adapters, close_adapters
from app.api.deps import adapter_error_to_http
from app.config import settings
from app.database import get_db
from app.schemas.cases import (
    CaseDetail,
    CaseSearchRequest,
    CaseSearchResponse,
    HearingListResponse,
)
from app.services.activity import record_activity

router = APIRouter(prefix="/api", tags=["cases"])


@router.post("/cases/search", response_model=CaseSearchResponse)
def search_cases(
    payload: CaseSearchRequest, db: Session = Depends(get_db)
) -> CaseSearchResponse:
    adapters = build_adapters(settings)
    try:
        adapter = adapters["court"]
        result = adapter.search_cases(payload.query, payload.page, payload.page_size)  # type: ignore[attr-defined]
    except AdapterError as exc:
        record_activity(
            db,
            "cases",
            f"Case search failed: {exc}",
            level="error",
            details={"query": payload.query, "page": payload.page},
            provider="court",
            status=exc.code,
        )
        raise adapter_error_to_http(exc) from exc
    finally:
        close_adapters(adapters)

    record_activity(
        db,
        "cases",
        f"Case search for {payload.query!r}",
        details={
            "query": payload.query,
            "page": payload.page,
            "total": result["pagination"]["total"],
        },
        provider="court",
        status="success",
    )
    return CaseSearchResponse(
        query=result["query"],
        cases=result["cases"],
        pagination=result["pagination"],
        provider="court",
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/cases/{case_id}", response_model=CaseDetail)
def get_case(case_id: str, db: Session = Depends(get_db)) -> CaseDetail:
    adapters = build_adapters(settings)
    try:
        case = adapters["court"].get_case(case_id)  # type: ignore[attr-defined]
    except AdapterError as exc:
        raise adapter_error_to_http(exc) from exc
    finally:
        close_adapters(adapters)
    return CaseDetail.model_validate(case)


@router.get("/cases/{case_id}/hearings", response_model=HearingListResponse)
def get_hearings(case_id: str, db: Session = Depends(get_db)) -> HearingListResponse:
    adapters = build_adapters(settings)
    try:
        hearings = adapters["court"].get_hearings(case_id)  # type: ignore[attr-defined]
    except AdapterError as exc:
        raise adapter_error_to_http(exc) from exc
    finally:
        close_adapters(adapters)
    return HearingListResponse(case_id=case_id, hearings=hearings, provider="court")


@router.get("/cases/{case_id}/order", tags=["cases"])
def download_order(case_id: str, db: Session = Depends(get_db)) -> Response:
    adapters = build_adapters(settings)
    try:
        document = adapters["court"].download_order(case_id)  # type: ignore[attr-defined]
    except AdapterError as exc:
        raise adapter_error_to_http(exc) from exc
    finally:
        close_adapters(adapters)

    record_activity(
        db,
        "documents",
        f"Downloaded synthetic order for {case_id}",
        details={"case_id": case_id, "size_bytes": document["size_bytes"]},
        provider="court",
        status="success",
    )
    filename = quote(str(document["filename"]))
    return Response(
        content=document["content"],
        media_type=document["content_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
