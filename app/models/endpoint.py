"""Endpoint registry and verification evidence models."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


STATUS_VERIFIED = "VERIFIED"
STATUS_PENDING_CAPTURE = "PENDING_CAPTURE"
STATUS_AUTH_REQUIRED = "AUTH_REQUIRED"
STATUS_FAILED = "FAILED"

ALL_STATUSES = (
    STATUS_VERIFIED,
    STATUS_PENDING_CAPTURE,
    STATUS_AUTH_REQUIRED,
    STATUS_FAILED,
)


class Endpoint(Base):
    """A provider endpoint tracked by the verification engine."""

    __tablename__ = "endpoints"
    __table_args__ = (
        UniqueConstraint("provider", "name", name="uq_endpoints_provider_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(String(16))
    path: Mapped[str] = mapped_column(String(512))
    expected_schema: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(
        String(32), default=STATUS_PENDING_CAPTURE, index=True
    )
    implemented: Mapped[bool] = mapped_column(Boolean, default=True)
    last_tested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    evidence_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )


class Evidence(Base):
    """Immutable evidence record produced by one verification attempt."""

    __tablename__ = "verification_evidence"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    endpoint_id: Mapped[int] = mapped_column(
        ForeignKey("endpoints.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(64), index=True)
    endpoint_name: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), index=True)
    tested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    request_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    response_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    schema_validation: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_ref: Mapped[str | None] = mapped_column(String(160), nullable=True)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
