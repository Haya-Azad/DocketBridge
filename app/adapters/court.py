"""Adapter for the synthetic court portal.

The adapter demonstrates the full integration flow: obtain a CSRF token, sign
in, complete the fixture OTP step, keep cookies in a ``requests.Session`` and
use the refreshed CSRF token for state-changing requests.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

from app.adapters.base import (
    AdapterAuthError,
    AdapterNotFoundError,
    AdapterRateLimitError,
    AdapterResponseError,
    AdapterUnavailableError,
    BaseAdapter,
)
from app.security.redaction import safe_replay_headers

logger = logging.getLogger(__name__)


def extract_csrf_token(html: str) -> str | None:
    """Extract a CSRF token from a form input."""

    soup = BeautifulSoup(html or "", "html.parser")
    field = soup.find("input", {"name": "csrf_token"})
    if field and field.get("value"):
        return str(field["value"])
    match = re.search(r'name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)', html or "")
    return match.group(1) if match else None


class CourtAdapter(BaseAdapter):
    name = "court"
    display_name = "Synthetic Court Portal"
    description = "Session-cookie + CSRF + OTP integration against the local synthetic court portal."
    capabilities = ("authenticate", "search_cases", "case_detail", "hearings", "order_pdf")

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self.session = requests.Session()
        self.session.trust_env = False
        self.username = str(config.get("username", ""))
        self.password = str(config.get("password", ""))
        self.otp = str(config.get("otp", ""))
        self.csrf_token: str | None = None
        self.session.headers.update(
            {"User-Agent": "DocketBridge/1.0 (synthetic local integration)"}
        )

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _form_request(self, path: str, data: dict[str, str], *, stage: str) -> requests.Response:
        try:
            response = self.session.post(self._url(path), data=data, timeout=self.timeout)
        except requests.RequestException as exc:
            raise AdapterUnavailableError(
                f"Could not reach the synthetic court portal during {stage}",
                details={"reason": exc.__class__.__name__},
            ) from exc
        return response

    def authenticate(self, force: bool = False) -> dict[str, Any]:
        if self._authenticated and not force:
            return {"authenticated": True, "csrf_obtained": bool(self.csrf_token), "cached": True}

        self._authenticated = False
        self.csrf_token = None
        self.session.cookies.clear()

        try:
            login_page = self.session.get(self._url("/login"), timeout=self.timeout)
        except requests.RequestException as exc:
            raise AdapterUnavailableError(
                "Synthetic court portal is not reachable",
                details={"reason": exc.__class__.__name__},
            ) from exc
        if login_page.status_code != 200:
            raise AdapterResponseError(
                f"Unexpected login page status {login_page.status_code}",
                code="login_page_failed",
            )
        csrf = extract_csrf_token(login_page.text)
        if not csrf:
            raise AdapterResponseError("Login page did not contain a CSRF token", code="csrf_missing")

        login_response = self._form_request(
            "/login",
            {"username": self.username, "password": self.password, "csrf_token": csrf},
            stage="login",
        )
        if login_response.status_code == 403:
            raise AdapterAuthError("The synthetic portal rejected the CSRF token", code="csrf_rejected")
        if login_response.status_code == 401:
            raise AdapterAuthError("Synthetic portal credentials were rejected", code="invalid_credentials")
        if login_response.status_code == 429:
            retry_after = login_response.headers.get("Retry-After")
            raise AdapterRateLimitError(
                "Synthetic portal rate limit reached during login",
                retry_after=int(retry_after) if retry_after and retry_after.isdigit() else None,
            )
        if login_response.status_code != 200:
            raise AdapterResponseError(
                f"Unexpected login response status {login_response.status_code}",
                code="login_failed",
            )

        otp_csrf = extract_csrf_token(login_response.text) or csrf
        otp_response = self._form_request(
            "/otp", {"otp": self.otp, "csrf_token": otp_csrf}, stage="otp"
        )
        if otp_response.status_code == 403:
            raise AdapterAuthError("The synthetic portal rejected the OTP CSRF token", code="csrf_rejected")
        if otp_response.status_code == 401:
            raise AdapterAuthError("The synthetic portal rejected the development OTP", code="invalid_otp")
        if otp_response.status_code == 429:
            raise AdapterRateLimitError("Synthetic portal OTP attempts locked")
        if otp_response.status_code != 200:
            raise AdapterResponseError(
                f"Unexpected OTP response status {otp_response.status_code}",
                code="otp_failed",
            )

        try:
            session_response = self.session.get(self._url("/api/session"), timeout=self.timeout)
        except requests.RequestException as exc:
            raise AdapterUnavailableError(
                "Could not verify the authenticated session",
                details={"reason": exc.__class__.__name__},
            ) from exc
        if session_response.status_code != 200:
            raise AdapterAuthError("The synthetic portal session was not established", code="session_failed")
        payload = session_response.json()
        self.csrf_token = payload.get("csrf_token")
        self._authenticated = True
        logger.info("Authenticated to synthetic court portal as configured fixture user")
        return {
            "authenticated": True,
            "csrf_obtained": bool(self.csrf_token),
            "cached": False,
        }

    def _request(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        if not self._authenticated:
            self.authenticate()
        headers = safe_replay_headers(dict(kwargs.pop("headers", {}) or {}))
        if method.upper() not in {"GET", "HEAD", "OPTIONS"} and self.csrf_token:
            headers["X-CSRF-Token"] = self.csrf_token
        try:
            response = self.session.request(
                method,
                self._url(path),
                headers=headers,
                timeout=self.timeout,
                allow_redirects=True,
                **kwargs,
            )
        except requests.RequestException as exc:
            raise AdapterUnavailableError(
                "Synthetic court portal request failed",
                details={"reason": exc.__class__.__name__},
            ) from exc

        if response.status_code == 401:
            # Session may have expired: re-authenticate once and retry.
            self.authenticate(force=True)
            if method.upper() not in {"GET", "HEAD", "OPTIONS"}:
                headers["X-CSRF-Token"] = self.csrf_token or ""
            try:
                response = self.session.request(
                    method,
                    self._url(path),
                    headers=headers,
                    timeout=self.timeout,
                    allow_redirects=True,
                    **kwargs,
                )
            except requests.RequestException as exc:
                raise AdapterUnavailableError(
                    "Synthetic court portal request failed after re-authentication",
                    details={"reason": exc.__class__.__name__},
                ) from exc

        if response.status_code == 401:
            raise AdapterAuthError("Synthetic portal session is not authorized", code="auth_required")
        if response.status_code == 403:
            raise AdapterAuthError("Synthetic portal rejected the request (CSRF or access denied)", code="forbidden")
        if response.status_code == 404:
            raise AdapterNotFoundError("Requested synthetic record was not found")
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            raise AdapterRateLimitError(
                "Synthetic portal rate limit reached",
                retry_after=int(retry_after) if retry_after and retry_after.isdigit() else None,
            )
        if response.status_code >= 500:
            raise AdapterResponseError(
                f"Synthetic portal returned server error {response.status_code}",
                code="portal_server_error",
            )
        return response

    @staticmethod
    def _normalise_summary(raw: dict[str, Any]) -> dict[str, Any]:
        return {
            "case_id": str(raw.get("case_id", "")),
            "case_number": str(raw.get("case_number", "")),
            "title": str(raw.get("title", "")),
            "court": str(raw.get("court", "")),
            "case_type": str(raw.get("case_type", "")),
            "status": str(raw.get("status", "")),
            "filing_date": str(raw.get("filing_date", "")),
            "next_hearing_date": raw.get("next_hearing_date"),
        }

    @staticmethod
    def _normalise_case(raw: dict[str, Any]) -> dict[str, Any]:
        parties = [
            {"name": str(party.get("name", "")), "role": str(party.get("role", ""))}
            for party in raw.get("parties", [])
            if isinstance(party, dict)
        ]
        orders = []
        for order in raw.get("orders", []):
            orders.append(
                {
                    "order_id": str(order.get("order_id", "")),
                    "order_date": str(order.get("order_date", "")),
                    "title": str(order.get("title", "")),
                    "summary": str(order.get("summary", "")),
                    "download_endpoint": str(order.get("download_endpoint", "")),
                }
            )
        return {
            "case_id": str(raw.get("case_id", "")),
            "case_number": str(raw.get("case_number", "")),
            "title": str(raw.get("title", "")),
            "court": str(raw.get("court", "")),
            "jurisdiction": str(raw.get("jurisdiction", "")),
            "case_type": str(raw.get("case_type", "")),
            "status": str(raw.get("status", "")),
            "filing_date": str(raw.get("filing_date", "")),
            "judge": raw.get("judge"),
            "next_hearing_date": raw.get("next_hearing_date"),
            "parties": parties,
            "orders": orders,
            "provider": "court",
        }

    def search_cases(self, query: str = "", page: int = 1, page_size: int = 5) -> dict[str, Any]:
        response = self._request(
            "GET",
            "/api/cases/search",
            params={"query": query, "page": page, "page_size": page_size},
        )
        payload = response.json()
        return {
            "query": payload.get("query", query),
            "cases": [self._normalise_summary(item) for item in payload.get("cases", [])],
            "pagination": payload.get("pagination")
            or {
                "page": payload.get("page", page),
                "page_size": payload.get("page_size", page_size),
                "total": payload.get("total", 0),
                "total_pages": payload.get("total_pages", 0),
            },
        }

    def get_case(self, case_id: str) -> dict[str, Any]:
        response = self._request("GET", f"/api/cases/{quote(case_id, safe='')}")
        return self._normalise_case(response.json())

    def get_hearings(self, case_id: str) -> list[dict[str, Any]]:
        response = self._request("GET", f"/api/cases/{quote(case_id, safe='')}/hearings")
        payload = response.json()
        normalised = []
        for hearing in payload.get("hearings", []):
            normalised.append(
                {
                    "hearing_id": str(hearing.get("hearing_id", "")),
                    "hearing_date": str(hearing.get("hearing_date", "")),
                    "purpose": str(hearing.get("purpose", "")),
                    "courtroom": str(hearing.get("courtroom", "")),
                    "judge": hearing.get("judge"),
                    "status": str(hearing.get("status", "")),
                }
            )
        return normalised

    def download_order(self, case_id: str) -> dict[str, Any]:
        response = self._request("GET", f"/api/cases/{quote(case_id, safe='')}/order.pdf")
        content_type = response.headers.get("Content-Type", "").split(";")[0].strip()
        content = response.content
        if content_type and "pdf" not in content_type:
            raise AdapterResponseError(
                f"Expected a PDF but received {content_type}", code="unexpected_document_type"
            )
        if not content.startswith(b"%PDF"):
            raise AdapterResponseError("Downloaded document is not a PDF", code="invalid_pdf")
        disposition = response.headers.get("Content-Disposition", "")
        match = re.search(r'filename="?([^";]+)"?', disposition)
        return {
            "filename": match.group(1) if match else f"{case_id}.pdf",
            "content_type": content_type or "application/pdf",
            "content": content,
            "size_bytes": len(content),
        }

    def health_check(self) -> dict[str, Any]:
        try:
            response = self.session.get(self._url("/health"), timeout=min(self.timeout, 5))
            return {"reachable": response.status_code == 200, "status_code": response.status_code}
        except requests.RequestException:
            return {"reachable": False, "status_code": None}

    def close(self) -> None:
        self.session.close()
