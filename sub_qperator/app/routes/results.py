from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from sub_qperator.app.routes.deps import Svc

router = APIRouter(prefix="/api", tags=["results"])


@router.get("/results")
def results(svc: Svc) -> dict[str, Any]:
    return svc.results.summary()
