from __future__ import annotations

from fastapi import APIRouter

from contextdesk.app.routes.deps import Svc
from contextdesk.app.schemas import UsageSummary

router = APIRouter(prefix="/api", tags=["usage"])


@router.get("/usage")
def usage(svc: Svc) -> UsageSummary:
    return svc.usage.summary()
