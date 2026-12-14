from __future__ import annotations

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from sub_qperator.app.routes.deps import ERRORS, Svc
from sub_qperator.app.schemas import ErrorBody, MailCreated

router = APIRouter(prefix="/api/hooks", tags=["hooks"], responses={**ERRORS, 401: {"model": ErrorBody}})


@router.post("/{connector_name}", status_code=202)
async def hook(connector_name: str, request: Request, svc: Svc) -> MailCreated:
    """An inbound mail service's webhook, for the webhook connector of this name. The body is read as sent."""
    return await run_in_threadpool(
        svc.ingest.webhook, connector_name, headers=dict(request.headers), body=await request.body(),
        content_type=request.headers.get("content-type", ""), query=dict(request.query_params),
    )
