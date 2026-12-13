from __future__ import annotations

from fastapi import APIRouter

from qperator.app.routes.deps import ERRORS, Svc
from qperator.app.schemas import RulesOut

router = APIRouter(prefix="/api", tags=["notices"])


@router.get("/notices")
def rules(svc: Svc) -> RulesOut:
    return svc.rules.out()


@router.post("/notices", status_code=202, responses=ERRORS)
def rebuild_rules(svc: Svc) -> RulesOut:
    svc.rules.start()
    return svc.rules.out()
