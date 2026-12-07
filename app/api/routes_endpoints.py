"""Verification endpoint registry routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.endpoint import ALL_STATUSES, Endpoint
from app.schemas.verification import EndpointListResponse, EndpointOut

router = APIRouter(prefix="/api", tags=["endpoints"])


@router.get("/endpoints", response_model=EndpointListResponse)
def list_endpoints(
    provider: str | None = Query(default=None),
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> EndpointListResponse:
    if status and status not in ALL_STATUSES:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_status",
                "message": f"status must be one of {list(ALL_STATUSES)}",
                "details": {"supplied": status},
            },
        )
    stmt = select(Endpoint).order_by(Endpoint.provider, Endpoint.id)
    if provider:
        stmt = stmt.where(Endpoint.provider == provider)
    if status:
        stmt = stmt.where(Endpoint.status == status)
    rows = list(db.execute(stmt).scalars().all())
    return EndpointListResponse(
        items=[EndpointOut.model_validate(row) for row in rows], count=len(rows)
    )


@router.get("/endpoints/{endpoint_id}", response_model=EndpointOut)
def get_endpoint(endpoint_id: int, db: Session = Depends(get_db)) -> EndpointOut:
    endpoint = db.get(Endpoint, endpoint_id)
    if endpoint is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "endpoint_not_found", "message": f"No endpoint with id {endpoint_id}"},
        )
    return EndpointOut.model_validate(endpoint)
