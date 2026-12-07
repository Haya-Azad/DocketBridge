"""Dashboard HTML route."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import settings

router = APIRouter(tags=["dashboard"])

_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard(request: Request) -> HTMLResponse:
    template = _TEMPLATES.get_template("index.html")
    html = template.render(
        request=request,
        app_name=settings.app_name,
        version=settings.version,
        environment=settings.environment,
        portal_url=settings.mock_portal_url,
        gst_url=settings.gst_portal_url,
        portal_username=settings.portal_username,
        dev_otp=settings.portal_otp,
    )
    return HTMLResponse(html)
