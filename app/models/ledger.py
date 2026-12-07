"""Verification ledger, run item, and evidence hash-chain models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.endpoint import utcnow


class VerificationRun(Base):
    """Header record for a single verification execution."""

    __tablename__ = "verification_runs"

    run_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    trigger: Mapped[str] = mapped_column(String(32), default="manual")
    total: Mapped[int] = mapped_column(Integer, default=0)
    verified: Mapped[int] = mapped_column(Integer, default=0)
    pending_capture: Mapped[int] = mapped_column(Integer, default=0)
    auth_required: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)


class VerificationRunItem(Base):
    """Per-endpoint outcome recorded within a VerificationRun."""

    __tablename__ = "verification_run_items"
    __table_args__ = (
        UniqueConstraint("run_id", "endpoint_id", name="uq_run_items_run_endpoint"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("verification_runs.run_id", ondelete="CASCADE"),
        index=True,
    )
    endpoint_id: Mapped[int] = mapped_column(
        ForeignKey("endpoints.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(64), index=True)
    endpoint_name: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), index=True)
    schema_valid: Mapped[bool] = mapped_column(Boolean, default=False)
    response_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_id: Mapped[int | None] = mapped_column(
        ForeignKey("verification_evidence.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )


class EvidenceChain(Base):
    """Append-only SHA-256 hash-chain link over persisted Evidence rows."""

    __tablename__ = "evidence_chain"
    __table_args__ = (
        UniqueConstraint("evidence_id", name="uq_evidence_chain_evidence_id"),
        UniqueConstraint("sequence", name="uq_evidence_chain_sequence"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    evidence_id: Mapped[int] = mapped_column(
        ForeignKey("verification_evidence.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, index=True)
    algorithm: Mapped[str] = mapped_column(String(32), default="sha256")
    previous_hash: Mapped[str] = mapped_column(String(64))
    record_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
