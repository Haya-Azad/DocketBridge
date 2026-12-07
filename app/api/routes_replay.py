"""Restricted request replay route."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.adapters.base import AdapterError
from app.adapters.registry import build_adapters, close_adapters
from app.api.deps import adapter_error_to_http
from app.config import settings
from app.database import get_db
from app.schemas.replay import ReplayRequestIn, ReplayResponse
from app.services.activity import record_activity
from app.services.replay_service import (
    ReplayConnectionError,
    ReplayTimeoutError,
    ReplayValidationError,
    execute_replay,
)

router = APIRouter(prefix="/api", tags=["replay"])


@router.post("/replay", response_model=ReplayResponse)
def replay(
    payload: ReplayRequestIn, db: Session = Depends(get_db)
) -> ReplayResponse:
    adapters = build_adapters(settings)
    try:
        result = execute_replay(payload, settings, adapters)
    except ReplayValidationError as exc:
        record_activity(
            db,
            "replay",
            f"Replay rejected: {exc}",
            level="warning",
            details={"method": payload.method, "url": payload.url},
            status="failed",
        )
        raise HTTPException(
            status_code=400,
            detail={"code": "replay_rejected", "message": str(exc)},
        ) from exc
    except ReplayTimeoutError as exc:
        record_activity(
            db,
            "replay",
            f"Replay timed out: {exc}",
            level="error",
            details={"method": payload.method, "url": payload.url},
            status="failed",
        )
        raise HTTPException(
            status_code=504,
            detail={"code": "replay_timeout", "message": str(exc)},
        ) from exc
    except ReplayConnectionError as exc:
        record_activity(
            db,
            "replay",
            f"Replay connection failed: {exc}",
            level="error",
            details={"method": payload.method, "url": payload.url},
            status="failed",
        )
        raise HTTPException(
            status_code=502,
            detail={"code": "replay_connection_failed", "message": str(exc)},
        ) from exc
    except AdapterError as exc:
        record_activity(
            db,
            "replay",
            f"Replay authentication failed: {exc}",
            level="warning",
            details={"method": payload.method, "url": payload.url},
            status="auth_required",
        )
        raise adapter_error_to_http(exc) from exc
    finally:
        close_adapters(adapters)

    record_activity(
        db,
        "replay",
        f"Replayed {result['request']['method']} {result['request']['url']}",
        level="info" if result["outcome"] == "success" else "warning",
        details={
            "outcome": result["outcome"],
            "status": result["response"]["status"],
            "auth_strategy": result["request"]["auth_strategy"],
        },
        status=result["outcome"],
    )
    return ReplayResponse.model_validate(result)
