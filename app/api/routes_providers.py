"""Provider metadata endpoint."""

from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.registry import provider_descriptors
from app.config import settings
from app.database import get_db
from app.models.endpoint import Endpoint
from app.schemas.common import ProviderListResponse, ProviderOut

router = APIRouter(prefix="/api", tags=["providers"])


@router.get("/providers", response_model=ProviderListResponse)
def list_providers(db: Session = Depends(get_db)) -> ProviderListResponse:
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for endpoint in db.execute(select(Endpoint)).scalars().all():
        counts[endpoint.provider][endpoint.status] += 1

    providers = []
    for descriptor in provider_descriptors(settings):
        providers.append(
            ProviderOut(
                **descriptor,
                endpoint_counts=dict(counts.get(descriptor["name"], {})),
            )
        )
    return ProviderListResponse(providers=providers, count=len(providers))
