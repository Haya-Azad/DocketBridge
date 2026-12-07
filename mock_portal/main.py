"""Synthetic court portal.

The portal deliberately implements a realistic enough flow to practise
integrating with a protected legal portal:

* session-cookie authentication
* CSRF validation on state-changing requests
* a two-step password + OTP flow using a documented fixed development OTP
* protected search, case detail, hearing history and PDF endpoints
* pagination, realistic status codes and a fixed-window rate limiter

It is local-only, contains fictional records and must never be pointed at a
real government system.
"""

from __future__ import annotations

import math
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from mock_portal.config import config
from mock_portal.data import CASE_BY_ID, CASES, case_summary, search_cases
from mock_portal.gst import router as gst_router
from mock_portal.order_pdf import build_order_pdf
from mock_portal.security import PortalSession, limiter, store

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(
    title="Synthetic Court Portal",
    version="1.0.0",
    description=(
        "Development-only mock court portal used by DocketBridge. "
        "Every case, party, order and hearing is fictional."
    ),
    docs_url="/portal-docs",
    redoc_url=None,
)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.include_router(gst_router)


def _render(
    name: str,
    context: dict[str, Any],
    status_code: int = 200,
    session: PortalSession | None = None,
) -> HTMLResponse:
    template = templates.get_template(name)
    response = HTMLResponse(template.render(**context), status_code=status_code)
    if session is not None:
        response.set_cookie(
            config.cookie_name,
            session.sid,
            max_age=config.session_ttl_seconds,
            httponly=True,
            samesite="lax",
            path="/",
        )
    response.headers["Cache-Control"] = "no-store"
    return response


def _session(request: Request) -> PortalSession | None:
    return store.get(request.cookies.get(config.cookie_name))


def _ensure_session(request: Request) -> PortalSession:
    return _session(request) or store.create()


def _error(code: str, message: str, status_code: int, headers: dict[str, str] | None = None) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
        headers=headers,
    )


def _require_authenticated(request: Request) -> PortalSession:
    session = _session(request)
    if session is None:
        raise _error("auth_required", "A valid portal session is required", 401)
    if not session.authenticated:
        raise _error("auth_required", "Login and OTP verification are required", 401)
    return session


def _require_csrf(session: PortalSession, supplied: str | None) -> None:
    if not supplied or not secrets.compare_digest(session.csrf_token, supplied):
        raise _error("csrf_invalid", "CSRF token missing or invalid", 403)


def _enforce_rate_limit(session: PortalSession, request: Request) -> None:
    key = session.sid or (request.client.host if request.client else "unknown")
    allowed, retry_after = limiter.check(key)
    if not allowed:
        raise _error(
            "rate_limited",
            "Too many requests. Please retry later.",
            429,
            headers={"Retry-After": str(retry_after)},
        )


def _search_payload(query: str, page: int, page_size: int) -> dict[str, Any]:
    matches = search_cases(query)
    total = len(matches)
    total_pages = max(1, math.ceil(total / page_size)) if total else 0
    start = (page - 1) * page_size
    page_items = matches[start : start + page_size]
    return {
        "query": query,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": total_pages,
        "cases": [case_summary(case) for case in page_items],
    }


async def _json_or_form(request: Request) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    form = await request.form()
    return {key: form.get(key) for key in form.keys()}


@app.exception_handler(StarletteHTTPException)
async def portal_http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict):
        payload = {"error": detail}
    else:
        payload = {"error": {"code": f"http_{exc.status_code}", "message": str(detail)}}
    return JSONResponse(payload, status_code=exc.status_code, headers=exc.headers)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/login", status_code=303)


@app.get("/health", tags=["portal"])
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "synthetic-court-portal",
        "development_only": True,
        "sessions": store.count(),
    }


@app.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request) -> HTMLResponse:
    session = _ensure_session(request)
    return _render(
        "login.html",
        {
            "csrf_token": session.csrf_token,
            "authenticated": session.authenticated,
            "username": session.username,
            "error": None,
            "demo_username": config.username,
            "demo_password": config.password,
        },
        session=session,
    )


@app.post("/login", response_class=HTMLResponse, include_in_schema=False)
async def login_submit(request: Request) -> HTMLResponse:
    session = _session(request)
    form = await request.form()
    csrf = str(form.get("csrf_token") or "")
    username = str(form.get("username") or "")
    password = str(form.get("password") or "")

    if session is None:
        session = store.create()
        return _render(
            "login.html",
            {
                "csrf_token": session.csrf_token,
                "authenticated": False,
                "username": None,
                "error": "Your session expired. Please try again.",
                "demo_username": config.username,
                "demo_password": config.password,
            },
            status_code=403,
            session=session,
        )

    if not secrets.compare_digest(csrf, session.csrf_token):
        return _render(
            "login.html",
            {
                "csrf_token": session.csrf_token,
                "authenticated": False,
                "username": None,
                "error": "CSRF validation failed. Please retry the form.",
                "demo_username": config.username,
                "demo_password": config.password,
            },
            status_code=403,
            session=session,
        )

    valid_user = secrets.compare_digest(username, config.username)
    valid_password = secrets.compare_digest(password, config.password)
    if not (valid_user and valid_password):
        return _render(
            "login.html",
            {
                "csrf_token": session.csrf_token,
                "authenticated": False,
                "username": None,
                "error": "Invalid synthetic portal credentials.",
                "demo_username": config.username,
                "demo_password": config.password,
            },
            status_code=401,
            session=session,
        )

    session.pending_otp = True
    session.username = username
    session.otp_attempts = 0
    return _render(
        "otp.html",
        {
            "csrf_token": session.csrf_token,
            "username": username,
            "development_otp": config.otp,
            "error": None,
        },
        session=session,
    )


@app.post("/otp", response_class=HTMLResponse, include_in_schema=False)
async def otp_submit(request: Request) -> HTMLResponse:
    session = _session(request)
    if session is None or not session.pending_otp:
        raise _error("otp_flow_required", "Start the login flow again", 401)

    form = await request.form()
    csrf = str(form.get("csrf_token") or "")
    otp = str(form.get("otp") or "")

    if not secrets.compare_digest(csrf, session.csrf_token):
        raise _error("csrf_invalid", "CSRF token missing or invalid", 403)

    if session.otp_attempts >= 5:
        raise _error("otp_locked", "Too many OTP attempts. Start the login flow again.", 429)

    if not secrets.compare_digest(otp, config.otp):
        session.otp_attempts += 1
        return _render(
            "otp.html",
            {
                "csrf_token": session.csrf_token,
                "username": session.username,
                "development_otp": config.otp,
                "error": "Incorrect OTP. The synthetic fixture OTP is documented for local use.",
            },
            status_code=401,
            session=session,
        )

    session.authenticated = True
    session.pending_otp = False
    session.otp_attempts = 0
    # Rotate the CSRF token after authentication.
    session.csrf_token = secrets.token_urlsafe(32)
    return _render(
        "message.html",
        {
            "title": "Authentication complete",
            "message": "The synthetic court portal session is now authenticated.",
            "link": "/search",
            "link_text": "Open case search",
        },
        session=session,
    )


@app.get("/api/session", tags=["portal"])
def session_info(request: Request) -> dict[str, Any]:
    session = _require_authenticated(request)
    return {
        "authenticated": True,
        "username": session.username,
        "csrf_token": session.csrf_token,
        "expires_in_seconds": max(0, int(session.expires_at - time.time())),
        "development_only": True,
    }


@app.get("/search", response_class=HTMLResponse, include_in_schema=False)
def search_page(
    request: Request,
    query: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=5, ge=1, le=20),
) -> Response:
    session = _session(request)
    if session is None or not session.authenticated:
        return RedirectResponse(url="/login", status_code=303)
    try:
        _enforce_rate_limit(session, request)
    except HTTPException as exc:
        return _render(
            "message.html",
            {
                "title": "Rate limited",
                "message": exc.detail["message"] if isinstance(exc.detail, dict) else str(exc.detail),
                "link": "/search",
                "link_text": "Try again",
            },
            status_code=exc.status_code,
            session=session,
        )

    payload = _search_payload(query, page, page_size)
    return _render(
        "search.html",
        {
            **payload,
            "csrf_token": session.csrf_token,
            "username": session.username,
        },
        session=session,
    )


@app.get("/case/{case_id}", response_class=HTMLResponse, include_in_schema=False)
def case_page(request: Request, case_id: str) -> Response:
    session = _session(request)
    if session is None or not session.authenticated:
        return RedirectResponse(url="/login", status_code=303)
    case = CASE_BY_ID.get(case_id)
    if case is None:
        return _render(
            "message.html",
            {
                "title": "Case not found",
                "message": f"No synthetic case exists with id {case_id}.",
                "link": "/search",
                "link_text": "Back to search",
            },
            status_code=404,
            session=session,
        )
    return _render(
        "case.html",
        {"case": case, "csrf_token": session.csrf_token, "username": session.username},
        session=session,
    )


@app.get("/api/cases/search", tags=["portal-cases"])
def api_search_cases(
    request: Request,
    query: str = Query(default="", max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=5, ge=1, le=20),
) -> dict[str, Any]:
    session = _require_authenticated(request)
    _enforce_rate_limit(session, request)
    return _search_payload(query, page, page_size)


@app.post("/api/cases/search", tags=["portal-cases"])
async def api_search_cases_post(request: Request) -> dict[str, Any]:
    session = _require_authenticated(request)
    _enforce_rate_limit(session, request)
    payload = await _json_or_form(request)

    supplied_csrf = request.headers.get("x-csrf-token") or payload.get("csrf_token")
    _require_csrf(session, str(supplied_csrf) if supplied_csrf else None)

    query = str(payload.get("query") or "")
    try:
        page = max(1, int(payload.get("page") or 1))
        page_size = min(20, max(1, int(payload.get("page_size") or 5)))
    except (TypeError, ValueError):
        raise _error("validation_error", "page and page_size must be integers", 422)
    return _search_payload(query, page, page_size)


@app.get("/api/cases/{case_id}", tags=["portal-cases"])
def api_case_detail(request: Request, case_id: str) -> dict[str, Any]:
    session = _require_authenticated(request)
    _enforce_rate_limit(session, request)
    case = CASE_BY_ID.get(case_id)
    if case is None:
        raise _error("case_not_found", f"No synthetic case exists with id {case_id}", 404)
    return case


@app.get("/api/cases/{case_id}/hearings", tags=["portal-cases"])
def api_case_hearings(request: Request, case_id: str) -> dict[str, Any]:
    session = _require_authenticated(request)
    _enforce_rate_limit(session, request)
    case = CASE_BY_ID.get(case_id)
    if case is None:
        raise _error("case_not_found", f"No synthetic case exists with id {case_id}", 404)
    return {
        "case_id": case_id,
        "case_number": case["case_number"],
        "hearings": case["hearings"],
    }


@app.get("/api/cases/{case_id}/order.pdf", tags=["portal-cases"])
def api_case_order_pdf(request: Request, case_id: str) -> Response:
    session = _require_authenticated(request)
    _enforce_rate_limit(session, request)
    case = CASE_BY_ID.get(case_id)
    if case is None:
        raise _error("case_not_found", f"No synthetic case exists with id {case_id}", 404)
    if not case["orders"]:
        raise _error("order_not_found", "This synthetic case has no published order", 404)
    order = case["orders"][-1]
    pdf_bytes = build_order_pdf(case, order)
    filename = f"{case['case_id']}-{order['order_id']}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{quote(filename)}"',
            "Cache-Control": "no-store",
            "X-Synthetic-Record": "true",
        },
    )
