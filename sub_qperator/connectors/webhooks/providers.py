"""Each provider's payload read as the message it carries, or as the parts to build one from."""

from __future__ import annotations

import logging
import re
from email import policy
from email.headerregistry import Address
from email.parser import HeaderParser
from email.utils import formataddr
from typing import Any

from sub_qperator.connectors.base import WebhookError, one_line
from sub_qperator.connectors.webhooks.build import GENERIC_TYPES, FilePart, Parts
from sub_qperator.connectors.webhooks.payload import Form, Payload
from sub_qperator.connectors.webhooks.readers import as_dict, as_list, b64, dicts, first, joined, json_value, text

log = logging.getLogger(__package__)  # records carry the package's name, as every module's do


def raw(p: Payload) -> bytes:
    """The body is the message itself (``message/rfc822`` or ``application/octet-stream``), or a form holds it."""
    if p.is_json:
        raise WebhookError("raw: the body must be the message itself, not JSON")
    if not p.is_form:
        return p.body
    form = p.form()
    for key in ("message", "email", "body-mime", "mime", "raw", "file"):
        value = form.raw(key)
        if value:
            return value
    for _, _, data in form.files.values():
        if data.strip():
            return data
    raise WebhookError("raw: the form holds no message")


def cloudmailin(p: Payload) -> bytes | Parts:
    """The JSON normalized format, the multipart normalized format, or the raw format (field ``message``)."""
    if p.is_json:
        data = p.json()
        if isinstance(data.get("message"), str) and not isinstance(data.get("headers"), dict):
            return data["message"].encode("utf-8")
        return _cloudmailin_json(data)
    form = p.form()
    return form.raw("message") or _cloudmailin_form(form)


def mailgun(p: Payload) -> bytes | Parts:
    """A route's form POST: ``body-mime`` when the route URL asks for MIME, else the parsed fields."""
    if p.is_json:
        raise WebhookError("mailgun: a route posts a form, not JSON")
    form = p.form()
    return form.raw("body-mime") or _mailgun_form(form)


def sendgrid(p: Payload) -> bytes | Parts:
    """Inbound Parse: the MIME in ``email`` with "send raw" on, else the parsed fields."""
    if p.is_json:
        raise WebhookError("sendgrid: Inbound Parse posts a form, not JSON")
    form = p.form()
    return form.raw("email") or _sendgrid_form(form)


def postmark(p: Payload) -> bytes | Parts:
    """The inbound JSON, or its ``RawEmail`` when "include raw email" is on."""
    data = p.json()
    mime = data.get("RawEmail")
    if isinstance(mime, str) and mime.strip():
        return mime.encode("utf-8")
    return _postmark_json(data)


# --- cloudmailin ----------------------------------------------------------------------------------------


def _cloudmailin_json(data: dict[str, Any]) -> Parts:
    headers = {str(k).lower().replace("-", "_"): v for k, v in as_dict(data.get("headers")).items()}
    envelope = as_dict(data.get("envelope"))
    attachments = [_cloudmailin_attachment(item) for item in dicts(data.get("attachments"))]
    return Parts(
        sender=first(headers.get("from")) or first(envelope.get("from")),
        to=joined(headers.get("to")) or joined(envelope.get("to")),
        cc=joined(headers.get("cc")),
        reply_to=first(headers.get("reply_to")),
        subject=first(headers.get("subject")),
        date=first(headers.get("date")),
        message_id=first(headers.get("message_id")),
        in_reply_to=joined(headers.get("in_reply_to"), " "),
        references=joined(headers.get("references"), " "),
        delivered_to=first(envelope.get("to")),
        plain=text(data.get("plain")),
        html=text(data.get("html")),
        attachments=attachments,
    )


def _cloudmailin_attachment(item: dict[str, Any]) -> FilePart:
    name = text(item.get("file_name") or item.get("filename"))
    content = item.get("content")
    if not isinstance(content, str) or not content.strip():
        return _not_received(name)
    return FilePart(
        name,
        text(item.get("content_type")),
        b64(content, name),
        text(item.get("disposition")),
        text(item.get("content_id")),
    )


def _cloudmailin_form(form: Form) -> Parts:
    headers = _cloudmailin_headers(form)
    files = form.files_in_order(r"attachments\[(\d+)\]")
    return Parts(
        sender=headers.get("from") or form.text("envelope[from]"),
        to=headers.get("to") or form.text("envelope[to]"),
        cc=headers.get("cc"),
        reply_to=headers.get("reply_to"),
        subject=headers.get("subject"),
        date=headers.get("date"),
        message_id=headers.get("message_id"),
        in_reply_to=headers.get("in_reply_to"),
        references=headers.get("references"),
        delivered_to=form.text("envelope[to]"),
        plain=form.text("plain"),
        html=form.text("html"),
        attachments=[FilePart(filename, content_type, data) for _, (filename, content_type, data) in files],
    )


def _cloudmailin_headers(form: Form) -> dict[str, str]:
    """The ``headers[Name]`` fields, keyed as the JSON format keys them."""
    headers: dict[str, str] = {}
    for key in form.fields:
        found = re.fullmatch(r"headers\[([^\]]+)\]", key)
        if found:
            headers.setdefault(found.group(1).lower().replace("-", "_"), form.text(key) or "")
    return headers


# --- mailgun --------------------------------------------------------------------------------------------


def _mailgun_form(form: Form) -> Parts:
    listed = _mailgun_headers(form)

    def header(name: str) -> str | None:
        return form.text(name, any_case=True) or listed.get(name.lower())

    attachments = _mailgun_attachments(form)
    return Parts(
        sender=header("from") or form.text("sender"),
        to=header("to") or form.text("recipient"),
        cc=header("cc"),
        reply_to=header("reply-to"),
        subject=header("subject"),
        date=header("date"),
        message_id=header("message-id"),
        in_reply_to=header("in-reply-to"),
        references=header("references"),
        delivered_to=form.text("recipient"),
        plain=form.text("body-plain"),
        html=form.text("body-html"),
        attachments=attachments,
    )


def _mailgun_headers(form: Form) -> dict[str, str]:
    """``message-headers``: a JSON list of [name, value] pairs, the first value of a name kept."""
    headers: dict[str, str] = {}
    for pair in as_list(json_value(form.text("message-headers"))):
        if isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str):
            headers.setdefault(pair[0].lower(), text(pair[1]) or "")
    return headers


def _mailgun_attachments(form: Form) -> list[FilePart]:
    inline = {str(v): str(k) for k, v in as_dict(json_value(form.text("content-id-map"))).items()}
    attachments = []
    for key, (filename, content_type, data) in form.files_in_order(r"attachment-(\d+)"):
        cid = inline.get(key)
        attachments.append(FilePart(filename, content_type, data, "inline" if cid else None, cid))
    return attachments


# --- sendgrid -------------------------------------------------------------------------------------------


def _sendgrid_form(form: Form) -> Parts:
    charsets = as_dict(json_value(form.text("charsets")))

    def field(name: str) -> str | None:
        return form.text(name, text(charsets.get(name)))

    head = HeaderParser(policy=policy.compat32).parsestr((field("headers") or "") + "\n\n", headersonly=True)

    def header(name: str) -> str | None:
        value = head.get(name)
        return str(value) if value is not None else None

    envelope = as_dict(json_value(field("envelope")))
    attachments = _sendgrid_attachments(form)
    return Parts(
        sender=field("from") or header("From"),
        to=field("to") or header("To"),
        cc=field("cc") or header("Cc"),
        reply_to=header("Reply-To"),
        subject=field("subject") or header("Subject"),
        date=header("Date"),
        message_id=header("Message-ID"),
        in_reply_to=header("In-Reply-To"),
        references=header("References"),
        delivered_to=first(envelope.get("to")),
        plain=field("text"),
        html=field("html"),
        attachments=attachments,
    )


def _sendgrid_attachments(form: Form) -> list[FilePart]:
    info = as_dict(json_value(form.text("attachment-info")))
    attachments = []
    for key, (filename, content_type, data) in form.files_in_order(r"attachment(\d+)"):
        meta = as_dict(info.get(key))
        cid = text(meta.get("content-id"))
        declared = content_type if content_type and content_type not in GENERIC_TYPES else text(meta.get("type"))
        name = filename or text(meta.get("filename")) or text(meta.get("name"))
        attachments.append(FilePart(name, declared or content_type, data, "inline" if cid else None, cid))
    return attachments


# --- postmark -------------------------------------------------------------------------------------------


def _postmark_json(data: dict[str, Any]) -> Parts:
    headers = _postmark_headers(data)
    attachments = [_postmark_attachment(item) for item in dicts(data.get("Attachments"))]
    return Parts(
        sender=_postmark_sender(data) or headers.get("from"),
        to=text(data.get("To")) or headers.get("to"),
        cc=text(data.get("Cc")) or headers.get("cc"),
        reply_to=text(data.get("ReplyTo")) or headers.get("reply-to"),
        subject=text(data.get("Subject")) or headers.get("subject"),
        date=text(data.get("Date")) or headers.get("date"),
        message_id=headers.get("message-id"),
        in_reply_to=headers.get("in-reply-to"),
        references=headers.get("references"),
        delivered_to=text(data.get("OriginalRecipient")),
        plain=text(data.get("TextBody")),
        html=text(data.get("HtmlBody")),
        attachments=attachments,
    )


def _postmark_headers(data: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for item in dicts(data.get("Headers")):
        if isinstance(item.get("Name"), str):
            headers.setdefault(item["Name"].lower(), text(item.get("Value")) or "")
    return headers


def _postmark_attachment(item: dict[str, Any]) -> FilePart:
    name = text(item.get("Name"))
    content = item.get("Content")
    if not isinstance(content, str) or not content.strip():
        return _not_received(name)
    cid = text(item.get("ContentID"))
    return FilePart(name, text(item.get("ContentType")), b64(content, name), "inline" if cid else None, cid)


def _postmark_sender(data: dict[str, Any]) -> str | None:
    full = as_dict(data.get("FromFull"))
    name = text(full.get("Name")) or text(data.get("FromName"))
    return _address(name, text(full.get("Email")) or text(data.get("From")))


# --- shared ---------------------------------------------------------------------------------------------


def _address(name: str | None, addr: str | None) -> str | None:
    if not addr:
        return None
    if not name:
        return addr
    try:
        return str(Address(display_name=one_line(name, 200), addr_spec=addr.strip()))
    except Exception:  # noqa: BLE001 - an address the header registry refuses keeps its plain form
        return formataddr((one_line(name, 200), addr.strip()))


def _not_received(name: str | None) -> FilePart:
    """A note in place of an attachment the mail service kept and did not send."""
    label = name or "attachment"
    log.warning("webhook: attachment %r came without content (stored by the mail service)", label)
    note = f"The mail service kept the attachment {label!r} and did not send its content with the mail.\n"
    return FilePart(f"{label} (not received).txt", "text/plain", note.encode("utf-8"))
