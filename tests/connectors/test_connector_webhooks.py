"""Each provider's webhook turns into the same Mail through parse_mime; each auth check holds and fails."""

from __future__ import annotations

import base64
import json
import time
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser

import pytest
from connector_samples import (
    BOUNDARY,
    CC,
    DATE,
    FROM,
    HTML,
    IN_REPLY_TO,
    MESSAGE_ID,
    PDF,
    PDF_NAME,
    PDF_SHA,
    PLAIN,
    REFERENCES,
    SENDER,
    SUBJECT,
    TO,
    as_framework,
    canonical_raw,
    cloudmailin_json,
    cloudmailin_raw_fields,
    mailgun_fields,
    mailgun_signature,
    multipart,
    postmark_json,
    sendgrid_fields,
)

from sub_qperator.connectors import ConnectorConfigError, WebhookError, verify_webhook, webhook_to_mime, webhooks
from sub_qperator.mail import parse_mime
from sub_qperator.types import ConnectorDef


def comparable(raw: bytes) -> tuple[dict, dict[str, bytes]]:
    mail, blobs = parse_mime(raw, "test")
    return mail.model_dump(exclude={"id", "connector"}), blobs


def cases(*, html_only: bool = False) -> dict[str, tuple[str, dict]]:
    raw = canonical_raw(html_only=html_only)
    found: dict[str, tuple[str, dict]] = {
        "raw": ("raw", {"body": raw, "content_type": "message/rfc822"}),
        "raw-octet-stream": ("raw", {"body": raw, "content_type": "application/octet-stream"}),
        "cloudmailin-json": (
            "cloudmailin",
            {"body": json.dumps(cloudmailin_json(html_only=html_only)).encode(), "content_type": "application/json"},
        ),
        "postmark-json": (
            "postmark",
            {"body": json.dumps(postmark_json(html_only=html_only)).encode(), "content_type": "application/json"},
        ),
        "postmark-raw-email": (
            "postmark",
            {"body": json.dumps(postmark_json(raw=raw)).encode(), "content_type": "application/json"},
        ),
    }
    forms = {
        "cloudmailin-raw": ("cloudmailin", cloudmailin_raw_fields(raw), []),
        "mailgun-parsed": ("mailgun", *mailgun_fields(html_only=html_only)),
        "mailgun-mime": ("mailgun", [("recipient", TO), ("sender", SENDER), ("body-mime", raw)], []),
        "sendgrid-parsed": ("sendgrid", *sendgrid_fields(html_only=html_only)),
        "sendgrid-raw": ("sendgrid", [("to", TO), ("from", FROM), ("subject", SUBJECT), ("email", raw)], []),
    }
    for name, (provider, fields, files) in forms.items():
        body, content_type = multipart(fields, files)
        found[f"{name}-body"] = (provider, {"body": body, "content_type": content_type})
        form, uploads = as_framework(fields, files)  # as FastAPI hands it over, the body already read
        found[f"{name}-framework"] = (
            provider,
            {"body": b"", "content_type": content_type, "form": form, "files": uploads},
        )
    return found


REFERENCE, REFERENCE_BLOBS = comparable(canonical_raw())
CASES = cases()
HTML_REFERENCE, _ = comparable(canonical_raw(html_only=True))
HTML_CASES = cases(html_only=True)


def test_the_reference_mail_reads_as_written() -> None:
    assert REFERENCE["sender"] == FROM
    assert REFERENCE["to"] == [TO]
    assert REFERENCE["cc"] == [CC]
    assert REFERENCE["subject"] == SUBJECT
    assert REFERENCE["message_id"] == MESSAGE_ID
    assert REFERENCE["in_reply_to"] == IN_REPLY_TO
    assert REFERENCE["references"] == REFERENCES.split()
    assert REFERENCE["received_at"] == datetime(2026, 12, 8, 8, 15, tzinfo=UTC)
    assert "24 Paletten (18.400 kg)" in REFERENCE["body"]
    [attachment] = REFERENCE["attachments"]
    assert (attachment["filename"], attachment["content_type"], attachment["sha256"]) == (
        PDF_NAME,
        "application/pdf",
        PDF_SHA,
    )
    assert attachment["to_model"] is True
    assert REFERENCE_BLOBS == {PDF_SHA: PDF}


@pytest.mark.parametrize("case", sorted(CASES))
def test_every_provider_gives_the_same_mail(case: str) -> None:
    provider, kwargs = CASES[case]
    mail, blobs = comparable(webhook_to_mime(provider, **kwargs))
    assert mail == REFERENCE
    assert blobs == {PDF_SHA: PDF}


@pytest.mark.parametrize("case", sorted(c for c in HTML_CASES if "raw" not in c and "mime" not in c))
def test_an_html_only_mail_reads_the_same_everywhere(case: str) -> None:
    provider, kwargs = HTML_CASES[case]
    mail, _ = comparable(webhook_to_mime(provider, **kwargs))
    assert mail == HTML_REFERENCE
    assert "bitte holen Sie am 10.12.2026 in Köln 24 Paletten" in mail["body"]
    assert "<p>" not in mail["body"]


def test_the_same_payload_gives_the_same_bytes() -> None:
    body = json.dumps(cloudmailin_json()).encode()
    first = webhook_to_mime("cloudmailin", body=body, content_type="application/json")
    assert first == webhook_to_mime("cloudmailin", body=body, content_type="application/json")
    assert (
        parse_mime(first)[0].id
        == parse_mime(webhook_to_mime("cloudmailin", body=body, content_type="application/json"))[0].id
    )


def test_a_colon_offset_keeps_its_time_zone() -> None:
    payload = cloudmailin_json()
    payload["headers"]["date"] = "Fri, 1 Aug 2014 16:45:32 -04:00"
    raw = webhook_to_mime("cloudmailin", body=json.dumps(payload).encode(), content_type="application/json")
    assert parse_mime(raw)[0].received_at == datetime(2014, 8, 1, 20, 45, 32, tzinfo=UTC)


def test_an_iso_date_is_read() -> None:
    payload = postmark_json()
    payload["Date"] = "2026-12-08T09:15:00+01:00"
    raw = webhook_to_mime("postmark", body=json.dumps(payload).encode(), content_type="application/json")
    assert parse_mime(raw)[0].received_at == datetime(2026, 12, 8, 8, 15, tzinfo=UTC)


def test_sendgrid_fields_are_decoded_with_their_own_charset() -> None:
    fields, files = sendgrid_fields()
    fields = [(n, v) for n, v in fields if n not in ("text", "charsets")]
    fields += [
        ("text", PLAIN.encode("iso-8859-1")),
        ("charsets", json.dumps({"text": "iso-8859-1", "subject": "UTF-8"})),
    ]
    body, content_type = multipart(fields, files)
    mail, _ = parse_mime(webhook_to_mime("sendgrid", body=body, content_type=content_type))
    assert "in Köln 24 Paletten" in mail.body


def test_a_line_break_in_a_header_cannot_add_a_header() -> None:
    payload = postmark_json()
    payload["Subject"] = "Auftrag 4711\r\nBcc: someone@else.example"
    raw = webhook_to_mime("postmark", body=json.dumps(payload).encode(), content_type="application/json")
    assert b"\r\nBcc:" not in raw
    assert parse_mime(raw)[0].subject == "Auftrag 4711 Bcc: someone@else.example"


def test_a_generic_type_is_named_by_the_file_extension() -> None:
    payload = cloudmailin_json()
    payload["attachments"][0]["content_type"] = "application/octet-stream"
    mail, blobs = parse_mime(
        webhook_to_mime("cloudmailin", body=json.dumps(payload).encode(), content_type="application/json")
    )
    assert mail.attachments[0].content_type == "application/pdf"
    assert blobs == {PDF_SHA: PDF}


def test_an_attachment_kept_by_the_service_is_named_not_lost() -> None:
    payload = cloudmailin_json()
    payload["attachments"] = [
        {"file_name": "Lieferschein.pdf", "content_type": "application/pdf", "url": "https://store.example/x"}
    ]
    mail, _ = parse_mime(
        webhook_to_mime("cloudmailin", body=json.dumps(payload).encode(), content_type="application/json")
    )
    [note] = mail.attachments
    assert note.filename == "Lieferschein.pdf (not received).txt"
    assert "Lieferschein.pdf" in (note.text or "")
    assert "store.example" not in (note.text or "")


def test_a_forwarded_message_attachment_stays_a_message() -> None:
    payload = postmark_json()
    payload["Attachments"].append(
        {
            "Name": "original.eml",
            "Content": base64.b64encode(canonical_raw(subject="Original")).decode(),
            "ContentType": "message/rfc822",
            "ContentLength": 1,
        }
    )
    mail, blobs = parse_mime(
        webhook_to_mime("postmark", body=json.dumps(payload).encode(), content_type="application/json")
    )
    assert "Subject: Original" in mail.body
    assert len(blobs) == 1  # the PDF; the forwarded mail's own PDF is the same bytes


def test_cloudmailin_multipart_normalized_format() -> None:
    fields = [
        ("headers[From]", FROM),
        ("headers[To]", TO),
        ("headers[Subject]", SUBJECT),
        ("headers[Date]", DATE),
        ("headers[Message-ID]", MESSAGE_ID),
        ("envelope[to]", TO),
        ("envelope[from]", SENDER),
        ("plain", PLAIN),
        ("html", HTML),
    ]
    body, content_type = multipart(fields, [("attachments[0]", PDF_NAME, "application/pdf", PDF)])
    mail, blobs = parse_mime(webhook_to_mime("cloudmailin", body=body, content_type=content_type))
    assert (mail.subject, mail.sender, mail.message_id) == (SUBJECT, FROM, MESSAGE_ID)
    assert mail.received_at == datetime(2026, 12, 8, 8, 15, tzinfo=UTC)
    assert mail.attachments[0].filename == PDF_NAME
    assert blobs == {PDF_SHA: PDF}


def test_query_parameters_beside_a_raw_body_are_not_a_form() -> None:
    raw = canonical_raw()
    assert webhook_to_mime("raw", body=raw, content_type="message/rfc822", form={"token": "abc"}) == raw


@pytest.mark.parametrize(
    ("provider", "body", "content_type"),
    [
        ("cloudmailin", b"{not json", "application/json"),
        ("postmark", b"[1, 2]", "application/json"),
        ("raw", b"", "message/rfc822"),
        ("raw", b'{"a": 1}', "application/json"),
        ("mailgun", b'{"a": 1}', "application/json"),
        ("sendgrid", b"", "multipart/form-data; boundary=x"),
    ],
)
def test_a_payload_without_a_mail_is_refused(provider: str, body: bytes, content_type: str) -> None:
    with pytest.raises(WebhookError):
        webhook_to_mime(provider, body=body, content_type=content_type)


def test_bad_base64_is_refused() -> None:
    payload = postmark_json()
    payload["Attachments"][0]["Content"] = "this is not base64!"
    with pytest.raises(WebhookError, match="base64"):
        webhook_to_mime("postmark", body=json.dumps(payload).encode(), content_type="application/json")


def test_an_oversized_payload_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(webhooks, "MAX_MESSAGE_BYTES", 1000)
    with pytest.raises(WebhookError, match="limit"):
        webhook_to_mime("raw", body=canonical_raw(), content_type="message/rfc822")


def test_an_unknown_provider_is_a_setup_error() -> None:
    with pytest.raises(ConnectorConfigError, match="unknown webhook provider"):
        webhook_to_mime("mandrill", body=b"x", content_type="text/plain")


# --- beyond ASCII -----------------------------------------------------------------------------------------

SENDER_LAST_FIRST = "Müller, Anna"
NAMED_FROM = f"{SENDER_LAST_FIRST} <{SENDER}>"
NAMED_TO = "Bäcker, Jörg <orders@desk.example>"
NAMED_CC = "Ops Köln, Team <ops@acme.example>"
GREEK_SUBJECT = "Παραγγελία 4711: Abholung in Köln, café"
DELIVERY_NOTE = "Lieferschein Köln.pdf"


def named_cases() -> dict[str, tuple[str, dict]]:
    """Every provider path that writes the headers itself, as a service decodes them: the name's comma unquoted."""
    cloud = cloudmailin_json()
    cloud["headers"].update({"from": NAMED_FROM, "to": NAMED_TO, "cc": NAMED_CC, "subject": GREEK_SUBJECT})
    cloud["attachments"][0]["file_name"] = DELIVERY_NOTE
    mark = postmark_json()
    mark.update({"FromName": SENDER_LAST_FIRST, "To": NAMED_TO, "Cc": NAMED_CC, "Subject": GREEK_SUBJECT})
    mark["FromFull"]["Name"] = SENDER_LAST_FIRST
    mark["Attachments"][0]["Name"] = DELIVERY_NOTE
    found = {
        "cloudmailin-json": ("cloudmailin", {"body": json.dumps(cloud).encode(), "content_type": "application/json"}),
        "postmark-json": ("postmark", {"body": json.dumps(mark).encode(), "content_type": "application/json"}),
    }
    headers = [("headers[From]", NAMED_FROM), ("headers[To]", NAMED_TO), ("headers[Cc]", NAMED_CC)]
    forms = {
        "cloudmailin": (
            [*headers, ("headers[Subject]", GREEK_SUBJECT), ("headers[Date]", DATE), ("plain", PLAIN)],
            [("attachments[0]", DELIVERY_NOTE, "application/pdf", PDF)],
        )
    }
    named = {
        "from": NAMED_FROM,
        "to": NAMED_TO,
        "To": NAMED_TO,
        "cc": NAMED_CC,
        "Cc": NAMED_CC,
        "subject": GREEK_SUBJECT,
    }
    for provider, (fields, files) in (("mailgun", mailgun_fields()), ("sendgrid", sendgrid_fields())):
        forms[provider] = (
            [(n, named.get(n, v)) for n, v in fields],
            [(n, DELIVERY_NOTE, t, d) for n, _, t, d in files],
        )
    for provider, (fields, files) in forms.items():
        body, content_type = multipart(fields, files)
        found[f"{provider}-form-body"] = (provider, {"body": body, "content_type": content_type})
        form, uploads = as_framework(fields, files)
        found[f"{provider}-form-framework"] = (
            provider,
            {"body": b"", "content_type": content_type, "form": form, "files": uploads},
        )
    return found


NAMED_CASES = named_cases()


@pytest.mark.parametrize("case", sorted(NAMED_CASES))
def test_names_a_subject_and_a_file_name_beyond_ascii_read_back(case: str) -> None:
    provider, kwargs = NAMED_CASES[case]
    raw = webhook_to_mime(provider, **kwargs)
    assert raw.isascii()  # 7-bit: what is not ASCII travels as RFC 2047 encoded words
    [sender] = BytesParser(policy=policy.default).parsebytes(raw)["From"].addresses
    assert (sender.display_name, sender.addr_spec) == (SENDER_LAST_FIRST, SENDER)
    mail, blobs = parse_mime(raw)
    assert (mail.sender, mail.to, mail.cc, mail.subject) == (NAMED_FROM, [NAMED_TO], [NAMED_CC], GREEK_SUBJECT)
    assert [a.filename for a in mail.attachments] == [DELIVERY_NOTE]
    assert blobs == {PDF_SHA: PDF}


def test_a_header_no_7bit_mail_can_hold_is_left_out_not_the_mail(caplog: pytest.LogCaptureFixture) -> None:
    payload = cloudmailin_json()
    payload["headers"].update(
        {
            "from": "müller@bücher.example",
            "to": f"Anna <a@bücher.example>, {NAMED_TO}",
            "message_id": "<ü@acme.example>",
        }
    )
    mail, _ = parse_mime(
        webhook_to_mime("cloudmailin", body=json.dumps(payload).encode(), content_type="application/json")
    )
    assert (mail.sender, mail.to, mail.message_id, mail.subject) == ("", [NAMED_TO], None, SUBJECT)
    assert "dropped a From header" in caplog.text


# --- lone surrogates ---------------------------------------------------------------------------------------

LONE = "\ud800"  # half a pair: JSON can escape it, utf-7 can decode to it, no encoding can write it
TRUCK = "\U0001f69a"  # a whole pair: JSON escapes it as two halves, which must come through as one character
SEEN = "\N{REPLACEMENT CHARACTER}"


def lone_cases() -> dict[str, tuple[str, dict, dict]]:
    """Each adapter with a lone surrogate where it reads text, and the mail as it must read."""
    cloud = cloudmailin_json()
    cloud["headers"].update(
        {
            "from": f"Anna {LONE}Müller <{SENDER}>",
            "cc": f"Ops <ops{LONE}@acme.example>",
            "subject": f"Auftrag {LONE}{TRUCK}",
        }
    )
    cloud.update({"plain": f"Guten Tag{LONE}"})
    cloud["attachments"][0]["file_name"] = f"Lieferschein{LONE} {TRUCK}.pdf"
    mark = postmark_json()
    mark.update({"FromName": f"Anna {LONE}Müller", "Cc": f"Ops <ops{LONE}@acme.example>"})
    mark.update({"Subject": f"Auftrag {LONE}{TRUCK}", "TextBody": f"Guten Tag{LONE}"})
    mark["FromFull"]["Name"] = f"Anna {LONE}Müller"
    mark["Attachments"][0]["Name"] = f"Lieferschein{LONE} {TRUCK}.pdf"
    from_json = {  # an address with one is left out: no 7-bit header can hold it
        "sender": f"Anna {SEEN}Müller <{SENDER}>",
        "cc": [],
        "subject": f"Auftrag {SEEN}{TRUCK}",
        "body": f"Guten Tag{SEEN}",
        "files": [f"Lieferschein{SEEN} {TRUCK}.pdf"],
    }
    utf7 = {"subject": b"Auftrag +2AA-", "text": b"Guten Tag+2AA-"}  # +2AA- is utf-7 for \ud800 alone
    grid = sendgrid_fields()[0]
    grid = [(n, utf7.get(n, v)) for n, v in grid if n not in ("charsets", "attachment-info")] + [
        ("charsets", json.dumps({"subject": "utf-7", "text": "utf-7"})),
        ("attachment-info", json.dumps({"attachment1": {"filename": f"Lieferschein{LONE}.pdf"}})),
    ]
    grid_body, grid_type = multipart(grid, [("attachment1", "", "application/pdf", PDF)])
    gun = [
        (n, json.dumps([["Subject", f"Auftrag {LONE}"]]) if n == "message-headers" else v)
        for n, v in mailgun_fields()[0]
    ]
    gun_body, gun_type = multipart([(n, v) for n, v in gun if n != "subject"], mailgun_fields()[1])
    cloud_form = (
        (
            f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="headers[Subject]"\r\n'
            f"Content-Type: text/plain; charset=utf-7\r\n\r\nAuftrag +2AA-\r\n"
            f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="plain"\r\n\r\nGuten Tag\r\n'
            f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"attachments[0]\"; filename*=utf-7''Lieferschein+2AA-.pdf\r\n"
            f"Content-Type: application/pdf\r\n\r\n"
        ).encode()
        + PDF
        + f"\r\n--{BOUNDARY}--\r\n".encode()
    )
    typed = {"subject": f"Auftrag {LONE}", "text": f"Guten Tag{LONE}"}
    framework = as_framework(
        [(n, typed.get(n, v)) for n, v in sendgrid_fields()[0]], [("attachment1", f"Lieferschein{LONE}.pdf", "", PDF)]
    )
    from_form = {"subject": f"Auftrag {SEEN}", "files": [f"Lieferschein{SEEN}.pdf"]}
    return {
        "cloudmailin-json": (
            "cloudmailin",
            {"body": json.dumps(cloud).encode(), "content_type": "application/json"},
            from_json,
        ),
        "postmark-json": (
            "postmark",
            {"body": json.dumps(mark).encode(), "content_type": "application/json"},
            from_json,
        ),
        "sendgrid-utf7-charset": (
            "sendgrid",
            {"body": grid_body, "content_type": grid_type},
            {**from_form, "body": f"Guten Tag{SEEN}"},
        ),
        "mailgun-json-field": (
            "mailgun",
            {"body": gun_body, "content_type": gun_type},
            {"subject": f"Auftrag {SEEN}", "files": [PDF_NAME]},
        ),
        "cloudmailin-rfc2231-utf7": ("cloudmailin", {"body": cloud_form, "content_type": grid_type}, from_form),
        "sendgrid-framework": (
            "sendgrid",
            {"body": b"", "content_type": grid_type, "form": framework[0], "files": framework[1]},
            {**from_form, "body": f"Guten Tag{SEEN}"},
        ),
    }


LONE_CASES = lone_cases()


@pytest.mark.parametrize("case", sorted(LONE_CASES))
def test_a_lone_surrogate_reads_as_a_replacement_character(case: str) -> None:
    provider, kwargs, expected = LONE_CASES[case]
    raw = webhook_to_mime(provider, **kwargs)
    assert raw.isascii()
    mail, _ = parse_mime(raw)
    read = {"sender": mail.sender, "cc": mail.cc, "subject": mail.subject, "body": mail.body}
    read["files"] = [a.filename for a in mail.attachments]
    assert {key: read[key] for key in expected} == expected


# --- authentication -------------------------------------------------------------------------------------


def hook(provider: str, secret_env: dict[str, str], **settings: object) -> ConnectorDef:
    return ConnectorDef(
        kind="webhook", name=f"{provider}-in", settings={"provider": provider, **settings}, secret_env=secret_env
    )


def basic(credentials: str) -> str:
    return "Basic " + base64.b64encode(credentials.encode()).decode()


@pytest.fixture
def secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_HOOK_AUTH", "desk:s3cr3t pass")
    monkeypatch.setenv("CD_TEST_HOOK_TOKEN", "tok-7f3a9c")
    monkeypatch.setenv("CD_TEST_MAILGUN_KEY", "key-3ax6xnjp29jd6fds4gc373sgvjxteol0")


@pytest.mark.usefixtures("secrets")
@pytest.mark.parametrize("provider", ["cloudmailin", "postmark", "raw", "sendgrid"])
def test_basic_auth_from_the_url(provider: str) -> None:
    defn = hook(provider, {"auth": "CD_TEST_HOOK_AUTH"})
    assert verify_webhook(provider, defn, headers={"Authorization": basic("desk:s3cr3t pass")}, body=b"", form=None)
    assert not verify_webhook(provider, defn, headers={"Authorization": basic("desk:wrong")}, body=b"", form=None)
    assert not verify_webhook(provider, defn, headers={}, body=b"", form=None)


@pytest.mark.usefixtures("secrets")
def test_cloudmailin_bearer_and_fixed_header() -> None:
    defn = hook("cloudmailin", {"token": "CD_TEST_HOOK_TOKEN"})
    assert verify_webhook("cloudmailin", defn, headers={"authorization": "Bearer tok-7f3a9c"}, body=b"", form=None)
    assert verify_webhook("cloudmailin", defn, headers={"Authorization": "tok-7f3a9c"}, body=b"", form=None)
    assert not verify_webhook("cloudmailin", defn, headers={"Authorization": "Bearer tok-7f3a9"}, body=b"", form=None)


@pytest.mark.usefixtures("secrets")
def test_sendgrid_token_in_the_query_or_a_header() -> None:
    defn = hook("sendgrid", {"token": "CD_TEST_HOOK_TOKEN"})
    assert verify_webhook("sendgrid", defn, headers={}, body=b"", form={"token": "tok-7f3a9c", "to": TO})
    assert verify_webhook("sendgrid", defn, headers={"X-Sub-Qperator-Token": "tok-7f3a9c"}, body=b"", form=None)
    assert not verify_webhook("sendgrid", defn, headers={}, body=b"", form={"token": "nope"})
    custom = hook("sendgrid", {"token": "CD_TEST_HOOK_TOKEN"}, token_header="X-Inbound-Key", token_param="k")
    assert verify_webhook("sendgrid", custom, headers={"x-inbound-key": "tok-7f3a9c"}, body=b"", form=None)
    assert verify_webhook("sendgrid", custom, headers={}, body=b"", form={"k": "tok-7f3a9c"})
    assert not verify_webhook("sendgrid", custom, headers={"X-Sub-Qperator-Token": "tok-7f3a9c"}, body=b"", form=None)


@pytest.mark.usefixtures("secrets")
def test_mailgun_signature() -> None:
    defn = hook("mailgun", {"signing_key": "CD_TEST_MAILGUN_KEY"})
    fields, files = mailgun_fields("key-3ax6xnjp29jd6fds4gc373sgvjxteol0")
    form, _ = as_framework(fields, files)
    assert verify_webhook("mailgun", defn, headers={}, body=b"", form=form)
    assert not verify_webhook("mailgun", defn, headers={}, body=b"", form={**form, "token": form["token"] + "x"})
    assert not verify_webhook("mailgun", defn, headers={}, body=b"", form={**form, "signature": "0" * 64})
    assert not verify_webhook(
        "mailgun", defn, headers={}, body=b"", form={k: v for k, v in form.items() if k != "signature"}
    )


@pytest.mark.usefixtures("secrets")
def test_mailgun_signature_read_from_the_body() -> None:
    defn = hook("mailgun", {"signing_key": "CD_TEST_MAILGUN_KEY"})
    fields, files = mailgun_fields("key-3ax6xnjp29jd6fds4gc373sgvjxteol0")
    body, content_type = multipart(fields, files)
    assert verify_webhook("mailgun", defn, headers={"Content-Type": content_type}, body=body, form=None)
    now = str(int(time.time()))
    signed = {
        "signature": {
            "timestamp": now,
            "token": "abc",
            "signature": mailgun_signature("key-3ax6xnjp29jd6fds4gc373sgvjxteol0", now, "abc"),
        }
    }
    assert verify_webhook(
        "mailgun", defn, headers={"content-type": "application/json"}, body=json.dumps(signed).encode(), form=None
    )


@pytest.mark.usefixtures("secrets")
def test_mailgun_refuses_an_old_signature() -> None:
    key = "key-3ax6xnjp29jd6fds4gc373sgvjxteol0"
    old = str(int(time.time()) - 3600)
    form = {"timestamp": old, "token": "abc", "signature": mailgun_signature(key, old, "abc")}
    assert not verify_webhook(
        "mailgun", hook("mailgun", {"signing_key": "CD_TEST_MAILGUN_KEY"}), headers={}, body=b"", form=form
    )
    no_limit = hook("mailgun", {"signing_key": "CD_TEST_MAILGUN_KEY"}, max_age=0)
    assert verify_webhook("mailgun", no_limit, headers={}, body=b"", form=form)
    form["timestamp"] = "nan"
    assert not verify_webhook(
        "mailgun", hook("mailgun", {"signing_key": "CD_TEST_MAILGUN_KEY"}), headers={}, body=b"", form=form
    )


@pytest.mark.usefixtures("secrets")
def test_a_lone_surrogate_in_a_mailgun_signature_is_refused_not_raised() -> None:
    signed = {"signature": {"timestamp": str(int(time.time())), "token": LONE, "signature": "0" * 64}}
    defn = hook("mailgun", {"signing_key": "CD_TEST_MAILGUN_KEY"})
    headers = {"content-type": "application/json"}
    assert not verify_webhook("mailgun", defn, headers=headers, body=json.dumps(signed).encode())


@pytest.mark.usefixtures("secrets")
def test_a_webhook_for_another_provider_or_switched_off_is_refused() -> None:
    defn = hook("postmark", {"auth": "CD_TEST_HOOK_AUTH"})
    good = {"Authorization": basic("desk:s3cr3t pass")}
    assert not verify_webhook("cloudmailin", defn, headers=good, body=b"", form=None)
    off = defn.model_copy(update={"enabled": False})
    assert not verify_webhook("postmark", off, headers=good, body=b"", form=None)


def test_a_missing_secret_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CD_TEST_UNSET_SECRET", raising=False)
    with pytest.raises(ConnectorConfigError, match="CD_TEST_UNSET_SECRET"):
        verify_webhook("postmark", hook("postmark", {"auth": "CD_TEST_UNSET_SECRET"}), headers={}, body=b"", form=None)
    with pytest.raises(ConnectorConfigError, match="secret_env.auth"):
        verify_webhook("postmark", hook("postmark", {}), headers={}, body=b"", form=None)
    with pytest.raises(ConnectorConfigError, match="signing_key"):
        verify_webhook("mailgun", hook("mailgun", {}), headers={}, body=b"", form=None)


def test_only_a_webhook_connector_verifies() -> None:
    with pytest.raises(ConnectorConfigError):
        verify_webhook("raw", ConnectorDef(kind="imap", name="box"), headers={}, body=b"", form=None)
