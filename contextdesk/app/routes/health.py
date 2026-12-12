from __future__ import annotations

from fastapi import APIRouter

from contextdesk.app.routes.deps import Svc
from contextdesk.app.schemas import Health

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health(svc: Svc) -> Health:
    return svc.health.health()
