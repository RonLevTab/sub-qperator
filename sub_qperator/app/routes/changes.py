from __future__ import annotations

from fastapi import APIRouter

from sub_qperator.app.routes.deps import ERRORS, Svc
from sub_qperator.app.schemas import ChangesOut

router = APIRouter(prefix="/api", tags=["changes"])


@router.get("/changes")
def changes(svc: Svc) -> ChangesOut:
    return svc.changes.latest()


@router.post("/changes", status_code=202, responses=ERRORS)
def ask_changes(svc: Svc) -> ChangesOut:
    return svc.changes.start()
