"""HAR upload and analysis route."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.har.parser import HarParseError, parse_har
from app.schemas.har import HarAnalyseResponse
from app.services.activity import record_activity

router = APIRouter(prefix="/api", tags=["har"])


@router.post("/har/analyse", response_model=HarAnalyseResponse)
async def analyse_har(
    file: UploadFile = File(...), db: Session = Depends(get_db)
) -> HarAnalyseResponse:
    raw = await file.read(settings.max_har_bytes + 1)
    if len(raw) > settings.max_har_bytes:
        raise HTTPException(
            status_code=413,
            detail={
                "code": "har_too_large",
                "message": f"HAR upload exceeds the {settings.max_har_bytes} byte limit",
            },
        )
    if not raw:
        raise HTTPException(
            status_code=400,
            detail={"code": "empty_har", "message": "Uploaded HAR file is empty"},
        )

    try:
        analysis = parse_har(raw, max_entries=settings.max_har_entries)
    except HarParseError as exc:
        record_activity(
            db,
            "har",
            f"HAR analysis rejected: {exc}",
            level="error",
            details={"filename": file.filename},
            status="failed",
        )
        raise HTTPException(
            status_code=422,
            detail={"code": "har_parse_error", "message": str(exc)},
        ) from exc

    record_activity(
        db,
        "har",
        f"Analysed HAR {file.filename or 'upload.har'}",
        details={
            "filename": file.filename,
            "bytes": len(raw),
            "requests": analysis["summary"]["total_requests"],
            "hosts": analysis["summary"]["host_count"],
            "failed_requests": analysis["summary"]["failed_count"],
        },
        status="success",
    )
    return HarAnalyseResponse(
        filename=file.filename or "upload.har",
        bytes_received=len(raw),
        analysis=analysis,
    )
