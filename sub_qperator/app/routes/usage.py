from __future__ import annotations

from fastapi import APIRouter

from sub_qperator.app.routes.deps import Svc
from sub_qperator.app.schemas import UsageSummary

router = APIRouter(prefix="/api", tags=["usage"])


@router.get("/usage")
def usage(svc: Svc) -> UsageSummary:
    return svc.usage.summary()
