"""Persist redacted activity and error records."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models.activity import ActivityLog
from app.security.redaction import redact_dict, redact_text


def record_activity(
    db: Session,
    category: str,
    message: str,
    *,
    level: str = "info",
    details: dict[str, Any] | None = None,
    provider: str | None = None,
    status: str | None = None,
) -> ActivityLog:
    """Append one redacted activity record and commit it."""

    row = ActivityLog(
        category=category,
        level=level.lower(),
        message=redact_text(message)[:2000],
        details=redact_dict(details) if details else None,
        provider=provider,
        status=status,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
