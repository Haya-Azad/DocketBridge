"""Configuration for the synthetic court and GST portals.

Every value is development-only.  Nothing in this package talks to a real
government portal.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class PortalConfig:
    username: str = os.getenv("PORTAL_USERNAME", "advocate")
    password: str = os.getenv("PORTAL_PASSWORD", "bridgepass123")
    otp: str = os.getenv("PORTAL_OTP", "246810")
    session_ttl_seconds: int = _env_int("PORTAL_SESSION_TTL_SECONDS", 1800)
    rate_limit_max: int = _env_int("PORTAL_RATE_LIMIT_MAX", 60)
    rate_limit_window_seconds: int = _env_int("PORTAL_RATE_LIMIT_WINDOW_SECONDS", 60)
    gst_client_id: str = os.getenv("GST_CLIENT_ID", "docketbridge-dev-client")
    gst_client_secret: str = os.getenv("GST_CLIENT_SECRET", "docketbridge-dev-secret")
    cookie_name: str = "mock_session"


config = PortalConfig()
