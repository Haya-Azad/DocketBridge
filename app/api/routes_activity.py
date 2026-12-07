"""Recent activity and error-log route used by the dashboard."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.activity import ActivityLog
from app.schemas.common import ActivityListResponse, ActivityOut

router = APIRouter(prefix="/api", tags=["activity"])


@router.get("/activity", response_model=ActivityListResponse)
def list_activity(
    limit: int = Query(default=30, ge=1, le=200),
    category: str | None = Query(default=None),
    level: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ActivityListResponse:
    stmt = select(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(limit)
    if category:
        stmt = stmt.where(ActivityLog.category == category)
    if level:
        stmt = stmt.where(ActivityLog.level == level.lower())
    rows = list(db.execute(stmt).scalars().all())
    return ActivityListResponse(
        items=[ActivityOut.model_validate(row) for row in rows], count=len(rows)
    )
