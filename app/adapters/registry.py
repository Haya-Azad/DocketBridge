"""Adapter registry and provider metadata."""

from __future__ import annotations

from typing import Any

from app.adapters.base import BaseAdapter
from app.adapters.court import CourtAdapter
from app.adapters.gst import GSTAdapter
from app.config import Settings


def build_adapters(settings: Settings) -> dict[str, BaseAdapter]:
    """Build one adapter instance per configured provider."""

    court = CourtAdapter(
        {
            "base_url": settings.mock_portal_url,
            "username": settings.portal_username,
            "password": settings.portal_password,
            "otp": settings.portal_otp,
            "timeout": settings.request_timeout_seconds,
        }
    )
    gst = GSTAdapter(
        {
            "base_url": settings.gst_portal_url,
            "client_id": settings.gst_client_id,
            "client_secret": settings.gst_client_secret,
            "timeout": settings.request_timeout_seconds,
        }
    )
    return {"court": court, "gst": gst}


def close_adapters(adapters: dict[str, BaseAdapter]) -> None:
    for adapter in adapters.values():
        try:
            adapter.close()
        except Exception:  # pragma: no cover - defensive
            pass


def provider_descriptors(settings: Settings) -> list[dict[str, Any]]:
    """Return safe provider metadata for the API and dashboard."""

    return [
        {
            "name": "court",
            "display_name": CourtAdapter.display_name,
            "description": CourtAdapter.description,
            "capabilities": list(CourtAdapter.capabilities),
            "configured": bool(settings.mock_portal_url),
            "base_url": settings.mock_portal_url,
            "auth_state": "configured",
        },
        {
            "name": "gst",
            "display_name": GSTAdapter.display_name,
            "description": GSTAdapter.description,
            "capabilities": list(GSTAdapter.capabilities),
            "configured": bool(settings.gst_portal_url),
            "base_url": settings.gst_portal_url,
            "auth_state": "configured",
        },
    ]
