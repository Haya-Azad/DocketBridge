"""DocketBridge FastAPI application."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import (
    routes_activity,
    routes_cases,
    routes_dashboard,
    routes_documents,
    routes_endpoints,
    routes_har,
    routes_health,
    routes_providers,
    routes_replay,
    routes_verification,
)
from app.config import settings
from app.database import init_db
from app.logging_config import configure_logging

logger = logging.getLogger(__name__)

TAGS_METADATA = [
    {"name": "system", "description": "Health and service information."},
    {"name": "providers", "description": "Configured integration providers."},
    {"name": "endpoints", "description": "Verification endpoint registry."},
    {"name": "har", "description": "HAR capture analysis and secret redaction."},
    {"name": "replay", "description": "Allow-listed HTTP request replay."},
    {"name": "cases", "description": "Synthetic legal case lookup."},
    {"name": "documents", "description": "Synthetic order PDF extraction."},
    {"name": "verification", "description": "Live endpoint verification and evidence."},
    {"name": "activity", "description": "Redacted recent activity and errors."},
]


def create_app() -> FastAPI:
    configure_logging(settings.log_level)
    init_db()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        init_db()
        yield

    application = FastAPI(
        title="DocketBridge API",
        version=settings.version,
        description=(
            "Evidence-driven legal portal integration engine. "
            "All integrations target synthetic local portals only. "
            "Verification states: VERIFIED, PENDING_CAPTURE, AUTH_REQUIRED and FAILED."
        ),
        openapi_tags=TAGS_METADATA,
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    static_dir = Path(__file__).resolve().parent / "static"
    application.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    application.include_router(routes_dashboard.router)
    application.include_router(routes_health.router)
    application.include_router(routes_providers.router)
    application.include_router(routes_endpoints.router)
    application.include_router(routes_har.router)
    application.include_router(routes_replay.router)
    application.include_router(routes_cases.router)
    application.include_router(routes_documents.router)
    application.include_router(routes_verification.router)
    application.include_router(routes_activity.router)

    @application.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict):
            payload = {"error": detail}
        else:
            payload = {
                "error": {
                    "code": f"http_{exc.status_code}",
                    "message": str(detail),
                    "details": None,
                }
            }
        return JSONResponse(status_code=exc.status_code, content=payload, headers=exc.headers)

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed",
                    "details": jsonable_encoder(exc.errors()),
                }
            },
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled application error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "An unexpected internal error occurred",
                    "details": None,
                }
            },
        )

    return application


app = create_app()
