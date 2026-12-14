from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from sub_qperator.app.routes.deps import ERRORS, FILE, Svc, file_response
from sub_qperator.app.schemas import MailCreated, PasteMail, TypedOrder
from sub_qperator.app.shared.errors import FieldError, Invalid

router = APIRouter(prefix="/api/mails", tags=["mails"], responses=ERRORS)

ADD_MAIL_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": PasteMail.model_json_schema()},
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {"file": {"type": "string", "format": "binary", "description": "A .eml or .txt mail, or a document: PDF, Word, Excel, an image, CSV."}},
                }
            },
        },
    }
}


@router.post("", openapi_extra=ADD_MAIL_BODY)
async def add_mail(request: Request, svc: Svc) -> MailCreated:
    """A mail as an uploaded .eml or .txt file, a document on its own (PDF, Word, Excel, an image, CSV), or pasted as JSON ``{text}``."""
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        upload = (await request.form()).get("file")
        if not isinstance(upload, UploadFile):
            raise Invalid("Send the mail as the form field file.", [FieldError(("body", "file"), "Missing.", "missing")])
        return await run_in_threadpool(svc.ingest.upload, await upload.read(), upload.filename or "mail.eml")
    try:
        pasted = PasteMail.model_validate_json(await request.body())
    except ValidationError as exc:
        raise Invalid.of(exc, "Send {text} as JSON, or a file as multipart form data.", ("body",)) from exc
    return await run_in_threadpool(svc.ingest.text, pasted.text, sender=pasted.sender, subject=pasted.subject)


@router.post("/typed")
def add_typed(body: TypedOrder, svc: Svc) -> MailCreated:
    """An order typed by hand: the typed fields become the mail Savant reads, and it fills the rest."""
    return svc.ingest.typed(body.values, body.note)


@router.get("/{mail_id}/raw", response_class=Response, responses=FILE)
def raw_mail(mail_id: str, svc: Svc) -> Response:
    return file_response(svc.queue.raw_mail(mail_id))


@router.get("/{mail_id}/attachments/{n}", response_class=Response, responses=FILE)
def attachment(mail_id: str, n: int, svc: Svc) -> Response:
    return file_response(svc.queue.attachment(mail_id, n), inline=True)
