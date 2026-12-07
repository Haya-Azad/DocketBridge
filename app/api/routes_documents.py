"""Synthetic legal order PDF extraction route."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.document_processing.extractor import DocumentExtractionError, extract_order_pdf
from app.schemas.documents import ExtractionResponse
from app.services.activity import record_activity

router = APIRouter(prefix="/api", tags=["documents"])


@router.post("/documents/extract", response_model=ExtractionResponse)
async def extract_document(
    file: UploadFile = File(...), db: Session = Depends(get_db)
) -> ExtractionResponse:
    raw = await file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail={
                "code": "document_too_large",
                "message": f"Document exceeds the {settings.max_upload_bytes} byte limit",
            },
        )
    if not raw:
        raise HTTPException(
            status_code=400,
            detail={"code": "empty_document", "message": "Uploaded document is empty"},
        )

    try:
        result = extract_order_pdf(raw, filename=file.filename or "upload.pdf")
    except DocumentExtractionError as exc:
        record_activity(
            db,
            "documents",
            f"Document extraction failed: {exc}",
            level="error",
            details={"filename": file.filename, "size_bytes": len(raw)},
            status="failed",
        )
        raise HTTPException(
            status_code=422,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc

    record_activity(
        db,
        "documents",
        f"Extracted order metadata from {file.filename or 'upload.pdf'}",
        details={
            "filename": file.filename,
            "pages": result["page_count"],
            "pending_fields": result["pending_verification"],
            "ocr_supported": result["ocr_supported"],
        },
        status="success",
    )
    return ExtractionResponse.model_validate(result)
