"""In-memory sessions, CSRF tokens, OTP state and rate limiting.

This module is intentionally simple and process-local because the portal is a
synthetic development fixture.  A production portal would use a shared session
store, rotating CSRF tokens and a real OTP provider.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field

from mock_portal.config import config


@dataclass
class PortalSession:
    sid: str
    csrf_token: str
    created_at: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    authenticated: bool = False
    pending_otp: bool = False
    username: str | None = None
    otp_attempts: int = 0

    @property
    def expires_at(self) -> float:
        return self.last_seen + config.session_ttl_seconds


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, PortalSession] = {}
        self._lock = threading.RLock()

    def create(self) -> PortalSession:
        session = PortalSession(
            sid=secrets.token_urlsafe(32), csrf_token=secrets.token_urlsafe(32)
        )
        with self._lock:
            self._sessions[session.sid] = session
        return session

    def get(self, sid: str | None) -> PortalSession | None:
        if not sid:
            return None
        with self._lock:
            session = self._sessions.get(sid)
            if session is None:
                return None
            if time.time() - session.last_seen > config.session_ttl_seconds:
                self._sessions.pop(sid, None)
                return None
            session.last_seen = time.time()
            return session

    def expire(self, sid: str) -> None:
        with self._lock:
            self._sessions.pop(sid, None)

    def expire_all(self) -> None:
        with self._lock:
            self._sessions.clear()

    def count(self) -> int:
        with self._lock:
            return len(self._sessions)


class RateLimiter:
    """Fixed-window per-key limiter suitable for a local demonstration."""

    def __init__(self, max_requests: int | None = None, window_seconds: int | None = None) -> None:
        self.max_requests = max_requests or config.rate_limit_max
        self.window_seconds = window_seconds or config.rate_limit_window_seconds
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def configure(self, max_requests: int | None = None, window_seconds: int | None = None) -> None:
        with self._lock:
            if max_requests is not None:
                self.max_requests = max_requests
            if window_seconds is not None:
                self.window_seconds = window_seconds
            self._hits.clear()

    def check(self, key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""

        now = time.time()
        with self._lock:
            hits = [stamp for stamp in self._hits.get(key, []) if now - stamp < self.window_seconds]
            if len(hits) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - hits[0])))
                self._hits[key] = hits
                return False, retry_after
            hits.append(now)
            self._hits[key] = hits
            return True, 0


store = SessionStore()
limiter = RateLimiter()


def reset_state(
    rate_limit_max: int | None = None, rate_limit_window_seconds: int | None = None
) -> None:
    """Reset portal state for tests or a clean local demo."""

    store.expire_all()
    limiter.configure(rate_limit_max, rate_limit_window_seconds)


def extract_csrf_from_cookie(session: PortalSession | None) -> str | None:
    return session.csrf_token if session else None
