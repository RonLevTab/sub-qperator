"""The request body as JSON or as a form, every form field kept as the bytes it was sent in."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from email import policy
from email.message import Message
from email.parser import HeaderParser
from email.utils import collapse_rfc2231_value
from typing import Any
from urllib.parse import parse_qsl

from sub_qperator.connectors.base import WebhookError
from sub_qperator.connectors.webhooks.readers import valid_unicode

FileField = tuple[str, str, bytes]


def media_type(content_type: str) -> str:
    return content_type.split(";", 1)[0].strip().lower()


@dataclass
class Form:
    """Form fields as bytes. ``exact``: read from the body as sent, so a field's own charset applies."""

    fields: dict[str, bytes]
    files: dict[str, FileField]
    charsets: dict[str, str] = field(default_factory=dict)
    exact: bool = False

    def raw(self, name: str) -> bytes | None:
        value = self.fields.get(name)
        if value is not None and value.strip():
            return value
        upload = self.files.get(name)
        return upload[2] if upload and upload[2].strip() else None

    def text(self, name: str, charset: str | None = None, *, any_case: bool = False) -> str | None:
        key: str | None = name if name in self.fields else None
        if key is None and any_case:
            key = next((k for k in self.fields if k.lower() == name.lower()), None)
        if key is None:
            return None
        data = self.fields[key]
        if not self.exact:
            return data.decode("utf-8", errors="replace")
        return _decode(data, charset or self.charsets.get(key))

    def files_in_order(self, pattern: str) -> list[tuple[str, FileField]]:
        """File fields in their numbered order (attachment-1, attachment-2, ...), any others after."""
        numbered = re.compile(pattern)

        def rank(key: str) -> tuple[int, int, str]:
            found = numbered.fullmatch(key)
            return (0, int(found.group(1)), "") if found else (1, 0, key)

        return [(key, self.files[key]) for key in sorted(self.files, key=rank)]


class Payload:
    def __init__(self, body: bytes, content_type: str, form: dict[str, str] | None, files: dict[str, FileField] | None):
        self.body = body
        self.content_type = content_type
        self.media = media_type(content_type)
        self._given = (form, files)
        self._form: Form | None = None

    @property
    def is_json(self) -> bool:
        if self.media == "application/json" or self.media.endswith("+json"):
            return True
        return self.media in ("", "text/plain") and self.body.lstrip()[:1] == b"{"

    @property
    def is_form(self) -> bool:
        """A form by its media type; ``form`` alone may only be the URL's query parameters."""
        form, files = self._given
        if self.media in ("multipart/form-data", "application/x-www-form-urlencoded"):
            return True
        return not self.body.strip() and bool(form or files)

    def json(self) -> dict[str, Any]:
        try:
            data = json.loads(self.body.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WebhookError(f"the payload is not valid JSON: {exc}") from None
        if not isinstance(data, dict):
            raise WebhookError("the JSON payload is not an object")
        return valid_unicode(data)

    def form(self) -> Form:
        if self._form is None:
            self._form = read_form(self.body, self.content_type, *self._given)
        return self._form


def read_form(body: bytes, content_type: str, form: dict[str, str] | None, files: dict[str, FileField] | None) -> Form:
    """The form as sent (parsed from the body when there is one), else as the web framework read it."""
    media = media_type(content_type)
    if body and media == "multipart/form-data":
        parsed = _multipart(body, content_type)
        if parsed is not None:
            return parsed
    if body and media == "application/x-www-form-urlencoded":
        return _urlencoded(body)
    fields = {k: valid_unicode(str(v)).encode("utf-8") for k, v in (form or {}).items()}
    uploads = {k: (valid_unicode(name), kind, data) for k, (name, kind, data) in (files or {}).items()}
    return Form(fields, uploads)


def _urlencoded(body: bytes) -> Form:
    fields: dict[str, bytes] = {}
    for key, value in parse_qsl(body.decode("latin-1"), keep_blank_values=True, encoding="latin-1"):
        fields.setdefault(key.encode("latin-1").decode("utf-8", errors="replace"), value.encode("latin-1"))
    return Form(fields, {}, exact=True)


def _multipart(body: bytes, content_type: str) -> Form | None:
    """multipart/form-data split by hand, so every field keeps its exact bytes."""
    chunks = _chunks(body, content_type)
    if chunks is None:
        return None
    form = Form({}, {}, exact=True)
    for chunk in chunks:
        if chunk.startswith(b"--"):
            break
        part = _part(chunk)
        if part is not None:
            _add(form, *part)
    return form


def _chunks(body: bytes, content_type: str) -> list[bytes] | None:
    """The body split at its boundary, what comes before the first one dropped."""
    match = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', content_type, re.IGNORECASE)
    if not match:
        return None
    delimiter = b"--" + (match.group(1) or match.group(2)).encode("latin-1")
    data = b"\r\n" + body
    separator = b"\r\n" + delimiter if b"\r\n" + delimiter in data else b"\n" + delimiter
    chunks = data.split(separator)
    return chunks[1:] if len(chunks) >= 2 else None


def _part(chunk: bytes) -> tuple[Message, bytes] | None:
    """A part's headers and content; its first line is the rest of the boundary line."""
    line_end = chunk.find(b"\n")
    if line_end < 0:
        return None
    part = chunk[line_end + 1 :]
    head, found, content = part.partition(b"\r\n\r\n")
    if not found:
        head, found, content = part.partition(b"\n\n")
    if not found:
        return None
    try:  # names and filenames come as raw UTF-8, the way browsers and mail services send them
        head_text = head.decode("utf-8")
    except UnicodeDecodeError:
        head_text = head.decode("latin-1")
    return HeaderParser(policy=policy.compat32).parsestr(head_text + "\r\n\r\n"), content


def _add(form: Form, headers: Message, content: bytes) -> None:
    name = headers.get_param("name", header="content-disposition")
    if not name:
        return
    name = valid_unicode(collapse_rfc2231_value(name))  # type: ignore[arg-type]
    filename = headers.get_filename()
    if filename is not None:
        form.files.setdefault(name, (valid_unicode(filename), headers.get_content_type(), content))
        return
    form.fields.setdefault(name, content)
    charset = headers.get_content_charset()
    if charset:
        form.charsets.setdefault(name, charset)


def _decode(data: bytes, charset: str | None) -> str:
    try:
        decoded = data.decode(charset or "utf-8", errors="replace")
    except LookupError:
        decoded = data.decode("utf-8", errors="replace")
    return valid_unicode(decoded)  # a declared charset such as utf-7 can still give lone surrogates
