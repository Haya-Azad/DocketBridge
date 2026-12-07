"""Application configuration.

All runtime configuration is supplied through environment variables prefixed
with ``DOCKETBRIDGE_`` (or a local ``.env`` file).  The defaults are safe,
development-only values for the synthetic portals that ship with the project.
"""

from __future__ import annotations

from functools import lru_cache
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Validated application settings."""

    model_config = SettingsConfigDict(
        env_prefix="DOCKETBRIDGE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "DocketBridge"
    version: str = "1.0.0"
    environment: str = "development"
    debug: bool = False
    host: str = "127.0.0.1"
    port: int = 8000

    # Persistence.  SQLite is the local default; the URL may be overridden for
    # tests or for a managed database in a future deployment.
    database_url: str = "sqlite:///./docketbridge.db"

    # Synthetic local portals.  These are the only hosts the replay engine is
    # allowed to contact by default.
    mock_portal_url: str = "http://127.0.0.1:9000"
    gst_portal_url: str = "http://127.0.0.1:9000/gst"

    # Development-only synthetic portal credentials.  They are not production
    # secrets and exist purely to exercise the authentication flow locally.
    portal_username: str = "advocate"
    portal_password: str = "bridgepass123"
    portal_otp: str = "246810"
    gst_client_id: str = "docketbridge-dev-client"
    gst_client_secret: str = "docketbridge-dev-secret"

    # Replay is restricted to an explicit allow-list of host:port values.
    allowed_replay_hosts: str = (
        "127.0.0.1:9000,localhost:9000,127.0.0.1:8000,localhost:8000"
    )

    request_timeout_seconds: float = Field(default=15.0, gt=0, le=60)
    max_har_bytes: int = Field(default=5_000_000, gt=0)
    max_upload_bytes: int = Field(default=10_000_000, gt=0)
    max_har_entries: int = Field(default=2000, gt=0)
    log_level: str = "INFO"

    # AWS integration is optional.  Local development never requires boto3 or
    # AWS credentials.
    aws_secret_arn: str | None = None
    load_aws_secrets: bool = False

    @field_validator("mock_portal_url", "gst_portal_url")
    @classmethod
    def _validate_portal_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("portal URL must be an absolute http(s) URL")
        if parsed.username or parsed.password:
            raise ValueError("portal URL must not embed credentials")
        return value.rstrip("/")

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        if not value or "://" not in value:
            raise ValueError("database_url must be a SQLAlchemy database URL")
        return value

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        normalised = value.upper()
        if normalised not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}")
        return normalised

    @field_validator("allowed_replay_hosts")
    @classmethod
    def _validate_allowed_hosts(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("allowed_replay_hosts must contain at least one host")
        return value

    @property
    def allowed_replay_host_set(self) -> set[str]:
        hosts = {item.strip().lower() for item in self.allowed_replay_hosts.split(",")}
        # Always include the configured synthetic portals so a custom port set
        # through the portal URL keeps working.
        for url in (self.mock_portal_url, self.gst_portal_url):
            parsed = urlparse(url)
            if parsed.hostname:
                port = parsed.port or (443 if parsed.scheme == "https" else 80)
                hosts.add(f"{parsed.hostname.lower()}:{port}")
        return {host for host in hosts if host}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings."""

    return Settings()


settings = get_settings()
