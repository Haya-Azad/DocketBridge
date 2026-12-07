"""Health endpoint."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import requests
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas.common import HealthResponse

router = APIRouter(tags=["system"])


def _probe(url: str) -> dict[str, Any]:
    try:
        response = requests.get(f"{url}/health", timeout=2.0)
        return {
            "reachable": response.status_code == 200,
            "status_code": response.status_code,
        }
    except requests.RequestException as exc:
        return {"reachable": False, "error": exc.__class__.__name__}


@router.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)) -> HealthResponse:
    database_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - defensive
        database_status = f"error: {exc.__class__.__name__}"

    court = _probe(settings.mock_portal_url)
    gst = _probe(settings.gst_portal_url)
    return HealthResponse(
        status="ok" if database_status == "ok" else "degraded",
        service=settings.app_name,
        version=settings.version,
        environment=settings.environment,
        database=database_status,
        mock_portal={"court": court, "gst": gst},
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
