"""Connect a mailbox: the sign-in's start, the provider's redirect back, and disconnect."""

from __future__ import annotations

import os
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from sub_qperator.app.routes.deps import ERRORS, Svc
from sub_qperator.app.schemas import MailAccount, MailProvider, OAuthStart
from sub_qperator.app.shared.errors import DomainError

router = APIRouter(prefix="/api/oauth", tags=["setup"], responses=ERRORS)
BACK = "/settings/connectors"


def redirect_uri(request: Request, provider: str) -> str:
    base = (os.environ.get("SUB_QPERATOR_PUBLIC_URL") or str(request.base_url)).rstrip("/")
    return f"{base}/api/oauth/{provider}/callback"


@router.get("")
def accounts(svc: Svc) -> list[MailAccount]:
    return svc.mail_oauth.accounts()


@router.get("/{provider}/start")
def start(provider: MailProvider, request: Request, svc: Svc) -> OAuthStart:
    return OAuthStart(url=svc.mail_oauth.start(provider, redirect_uri(request, provider)))


@router.get("/{provider}/callback", include_in_schema=False)
def callback(provider: MailProvider, svc: Svc, code: str | None = None, state: str | None = None,
             error: str | None = None, error_description: str | None = None) -> RedirectResponse:
    if error or not code or not state:
        reason = (error_description or error or "the sign-in returned no code").splitlines()[0][:200]
        return RedirectResponse(f"{BACK}?oauth_error={quote(reason)}", status_code=303)
    try:
        account = svc.mail_oauth.finish(provider, state, code)
    except DomainError as exc:
        return RedirectResponse(f"{BACK}?oauth_error={quote(exc.message)}", status_code=303)
    return RedirectResponse(f"{BACK}?connected={quote(account.address or account.label)}", status_code=303)


@router.post("/{provider}/disconnect")
def disconnect(provider: MailProvider, svc: Svc) -> list[MailAccount]:
    return svc.mail_oauth.disconnect(provider)
