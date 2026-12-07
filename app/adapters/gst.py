"""Adapter for the separate synthetic GST portal fixture."""

from __future__ import annotations

import logging
import time
from typing import Any
from urllib.parse import quote

import requests

from app.adapters.base import (
    AdapterAuthError,
    AdapterNotFoundError,
    AdapterRateLimitError,
    AdapterResponseError,
    AdapterUnavailableError,
    BaseAdapter,
)

logger = logging.getLogger(__name__)


class GSTAdapter(BaseAdapter):
    name = "gst"
    display_name = "Synthetic GST Portal"
    description = "Bearer-token integration against a separate synthetic GST returns fixture."
    capabilities = ("authenticate", "returns_lookup", "returns_search")

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self.session = requests.Session()
        self.session.trust_env = False
        self.client_id = str(config.get("client_id", ""))
        self.client_secret = str(config.get("client_secret", ""))
        self._access_token: str | None = None
        self._token_expires_at = 0.0
        self.session.headers.update(
            {"User-Agent": "DocketBridge/1.0 (synthetic local integration)"}
        )

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def authenticate(self, force: bool = False) -> dict[str, Any]:
        if self._access_token and not force and time.time() < self._token_expires_at:
            return {"authenticated": True, "token_obtained": True, "cached": True}
        try:
            response = self.session.post(
                self._url("/auth/token"),
                json={"client_id": self.client_id, "client_secret": self.client_secret},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise AdapterUnavailableError(
                "Synthetic GST portal is not reachable",
                details={"reason": exc.__class__.__name__},
            ) from exc
        if response.status_code == 401:
            raise AdapterAuthError("Synthetic GST client credentials were rejected", code="invalid_client")
        if response.status_code != 200:
            raise AdapterResponseError(
                f"Unexpected GST token status {response.status_code}", code="gst_token_failed"
            )
        payload = response.json()
        token = payload.get("access_token")
        if not token:
            raise AdapterResponseError("GST token response did not include access_token", code="gst_token_missing")
        self._access_token = str(token)
        self._token_expires_at = time.time() + max(60, int(payload.get("expires_in", 900)) - 30)
        self._authenticated = True
        logger.info("Authenticated to synthetic GST portal")
        return {
            "authenticated": True,
            "token_obtained": True,
            "token_type": payload.get("token_type", "Bearer"),
            "cached": False,
        }

    def _headers(self) -> dict[str, str]:
        if not self._access_token:
            self.authenticate()
        return {"Authorization": f"Bearer {self._access_token}"}

    def _request(self, path: str, params: dict[str, Any] | None = None) -> requests.Response:
        try:
            response = self.session.get(
                self._url(path), headers=self._headers(), params=params, timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise AdapterUnavailableError(
                "Synthetic GST portal request failed",
                details={"reason": exc.__class__.__name__},
            ) from exc

        if response.status_code == 401:
            self.authenticate(force=True)
            try:
                response = self.session.get(
                    self._url(path), headers=self._headers(), params=params, timeout=self.timeout
                )
            except requests.RequestException as exc:
                raise AdapterUnavailableError(
                    "Synthetic GST portal request failed after re-authentication",
                    details={"reason": exc.__class__.__name__},
                ) from exc
        if response.status_code == 401:
            raise AdapterAuthError("Synthetic GST token was rejected", code="auth_required")
        if response.status_code == 404:
            raise AdapterNotFoundError("Synthetic GST record was not found")
        if response.status_code == 429:
            raise AdapterRateLimitError("Synthetic GST portal rate limit reached")
        if response.status_code >= 500:
            raise AdapterResponseError(
                f"Synthetic GST portal returned server error {response.status_code}",
                code="gst_server_error",
            )
        return response

    @staticmethod
    def _normalise_record(raw: dict[str, Any]) -> dict[str, Any]:
        return {
            "gstin": str(raw.get("gstin", "")),
            "legal_name": str(raw.get("legal_name", "")),
            "trade_name": raw.get("trade_name"),
            "state": str(raw.get("state", "")),
            "registration_status": str(raw.get("registration_status", "")),
            "filing_periods": list(raw.get("filing_periods", [])),
            "provider": "gst",
        }

    def get_record(self, gstin: str) -> dict[str, Any]:
        response = self._request(f"/api/returns/{quote(gstin.upper(), safe='')}")
        return self._normalise_record(response.json())

    def search_records(self, query: str = "") -> dict[str, Any]:
        response = self._request("/api/returns", params={"query": query})
        payload = response.json()
        records = [self._normalise_record(item) for item in payload.get("records", [])]
        return {"query": query, "records": records, "count": len(records)}

    def health_check(self) -> dict[str, Any]:
        try:
            response = self.session.get(self._url("/health"), timeout=min(self.timeout, 5))
            return {"reachable": response.status_code == 200, "status_code": response.status_code}
        except requests.RequestException:
            return {"reachable": False, "status_code": None}

    def close(self) -> None:
        self.session.close()
