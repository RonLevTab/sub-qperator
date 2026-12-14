"""What every router shares: the services by dependency injection, the error answers, file downloads."""

from __future__ import annotations

import re
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import Depends, Request, Response

from sub_qperator.app.container import Services
from sub_qperator.app.models import FilePayload
from sub_qperator.app.schemas import ErrorBody

SHOWN_INLINE = ("application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp", "text/plain")


def services(request: Request) -> Services:
    return request.app.state.services


Svc = Annotated[Services, Depends(services)]

ERRORS: dict[int | str, dict[str, Any]] = {code: {"model": ErrorBody} for code in (404, 409, 422, 423)}

FILE: dict[int | str, dict[str, Any]] = {200: {"content": {"application/octet-stream": {}}, "description": "The file."}}


def file_response(file: FilePayload, *, inline: bool = False) -> Response:
    """A file to download; shown in the page only for types that cannot run script."""
    kind = file.media_type.split(";", 1)[0].strip().lower()
    mode = "inline" if inline and kind in SHOWN_INLINE else "attachment"
    fallback = re.sub(r'[^\x20-\x7e]|["\\]', "_", file.filename)
    headers = {
        "Content-Disposition": f"{mode}; filename=\"{fallback}\"; filename*=UTF-8''{quote(file.filename)}",
        "X-Content-Type-Options": "nosniff",
    }
    return Response(content=file.content, media_type=file.media_type, headers=headers)
