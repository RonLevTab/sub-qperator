"""IMAP and SMTP end to end against GreenMail (compose.mailtest.yaml); skipped when it is not running.

Mail goes in by SMTP through scripts/send_test_mails.py, comes out by IMAP through the connector, and
the replies go out through send_reply into the customer's mailbox.
"""

from __future__ import annotations

import imaplib
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
from connector_samples import PDF_NAME, PDF_SHA, canonical_raw

from sub_qperator.connectors import ConnectorError, Incoming, build_source, send_reply
from sub_qperator.connectors.imap import ImapSource, mailbox_name
from sub_qperator.mail import parse_mime
from sub_qperator.types import ConnectorDef

pytestmark = pytest.mark.mailserver

REPO = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"
ORDERS = "orders@desk.example"


@pytest.fixture(autouse=True)
def _greenmail_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_GREENMAIL_PW", "secret")
    monkeypatch.setenv("CD_TEST_GREENMAIL_TOKEN", "secret")  # GreenMail takes the password as the XOAUTH2 token


@pytest.fixture(autouse=True)
def _empty_inboxes() -> None:
    for user in ("orders", "customer"):
        imap = imaplib.IMAP4(HOST, 3143, timeout=10)
        imap.login(user, "secret")
        _, count = imap.select("INBOX")
        if count and count[0] and int(count[0]) > 0:
            imap.store("1:*", "+FLAGS", r"(\Deleted)")
            imap.expunge()
        imap.logout()


@pytest.fixture
def run() -> str:
    return uuid.uuid4().hex[:8]


def mailbox(user: str, secret_env: dict[str, str] | None = None, **settings: object) -> ConnectorDef:
    return ConnectorDef(
        kind="imap",
        name=f"{user}-inbox",
        settings={
            "host": HOST,
            "port": 3143,
            "ssl": False,
            "starttls": False,
            "username": user,
            "timeout": 10,
            **settings,
        },
        secret_env=secret_env or {"password": "CD_TEST_GREENMAIL_PW"},
    )


def smtp(**settings: object) -> ConnectorDef:
    return ConnectorDef(
        kind="smtp",
        name="reply",
        settings={
            "host": HOST,
            "port": 3025,
            "security": "none",
            "username": "orders",
            "from": f"Orders Desk <{ORDERS}>",
            "timeout": 10,
            **settings,
        },
        secret_env={"password": "CD_TEST_GREENMAIL_PW"},
    )


def send_mails(tmp_path: Path, run: str, count: int) -> list[str]:
    """Write ``count`` order mails as .eml files and send them with the script; their subjects."""
    files, subjects = [], []
    for n in range(1, count + 1):
        subject = f"Transportauftrag {run}-{n} – Köln → Genk"
        path = tmp_path / f"order-{n}.eml"
        path.write_bytes(canonical_raw(subject=subject, message_id=f"<{run}-{n}@acme.example>"))
        files.append(str(path))
        subjects.append(subject)
    done = subprocess.run(
        [
            sys.executable,
            str(REPO / "scripts" / "send_test_mails.py"),
            "--smtp",
            f"{HOST}:3025",
            "--to",
            ORDERS,
            *files,
        ],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=REPO,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.count("sent order-") == count
    return subjects


def poll_until(source: ImapSource, count: int, seconds: float = 10) -> list[Incoming]:
    items: list[Incoming] = []
    deadline = time.monotonic() + seconds
    while len(items) < count and time.monotonic() < deadline:
        items += source.poll()
        if len(items) < count:
            time.sleep(0.3)
    return items


def folder_state(user: str, folder: str) -> tuple[int, int]:
    """(messages, unseen messages) in a folder, read with a plain imaplib session."""
    imap = imaplib.IMAP4(HOST, 3143, timeout=10)
    imap.login(user, "secret")
    try:
        typ, count = imap.select(mailbox_name(folder), readonly=True)
        if typ != "OK":
            return 0, 0
        _, unseen = imap.search(None, "UNSEEN")
        return int(count[0] or 0), len(unseen[0].split())
    finally:
        imap.logout()


def test_poll_and_ack_into_a_done_folder(tmp_path: Path, run: str) -> None:
    subjects = send_mails(tmp_path, run, 2)
    source = build_source(mailbox("orders", done_folder=f"Done-{run}", failed_folder=f"Failed-{run}"))
    assert isinstance(source, ImapSource)
    items = poll_until(source, 2)
    mails = [parse_mime(item.raw, item.connector)[0] for item in items]
    assert sorted(m.subject for m in mails) == sorted(subjects)
    assert {m.message_id for m in mails} == {f"<{run}-1@acme.example>", f"<{run}-2@acme.example>"}
    assert all(m.attachments[0].filename == PDF_NAME and m.attachments[0].sha256 == PDF_SHA for m in mails)
    assert all(m.connector == "orders-inbox" for m in mails)
    assert folder_state("orders", "INBOX") == (2, 2)  # polling read with PEEK: still unseen

    for item in items:
        source.ack(item, ok=True)
    assert source.poll() == []
    source.close()
    assert build_source(mailbox("orders", done_folder=f"Done-{run}")).poll() == []
    assert folder_state("orders", "INBOX") == (0, 0)
    assert folder_state("orders", f"Done-{run}") == (2, 0)  # moved, and marked seen


def test_a_failed_message_goes_to_failed_or_waits_for_a_retry(tmp_path: Path, run: str) -> None:
    send_mails(tmp_path, run, 2)
    with_failed = build_source(mailbox("orders", failed_folder=f"Failed-{run}"))
    first, second = poll_until(with_failed, 2)
    with_failed.ack(first, ok=False)
    assert folder_state("orders", f"Failed-{run}") == (1, 1)  # moved, left unseen for a person to look at

    plain = build_source(mailbox("orders"))  # no folders: ok marks seen, a failure stays unseen
    [left] = poll_until(plain, 1)
    assert left.ref == second.ref
    plain.ack(left, ok=False)
    assert plain.poll() == []  # this source waits before it tries the message again
    assert folder_state("orders", "INBOX") == (1, 1)

    retry = build_source(mailbox("orders"))
    [again] = poll_until(retry, 1)
    retry.ack(again, ok=True)
    assert folder_state("orders", "INBOX") == (1, 0)  # kept in the inbox, marked seen
    assert build_source(mailbox("orders")).poll() == []


def test_xoauth2_login(tmp_path: Path, run: str) -> None:
    [subject] = send_mails(tmp_path, run, 1)
    source = build_source(mailbox("orders", secret_env={"oauth_token": "CD_TEST_GREENMAIL_TOKEN"}))
    [item] = poll_until(source, 1)
    assert parse_mime(item.raw)[0].subject == subject
    source.ack(item, ok=True)
    assert folder_state("orders", "INBOX") == (1, 0)


def test_without_move_the_message_is_copied_then_removed(tmp_path: Path, run: str) -> None:
    send_mails(tmp_path, run, 1)
    source = build_source(mailbox("orders", done_folder=f"Done-{run}"))
    [item] = poll_until(source, 1)
    source._session()
    source._caps.discard("MOVE")  # an older server: COPY, flag \Deleted, UID EXPUNGE
    source.ack(item, ok=True)
    assert folder_state("orders", "INBOX") == (0, 0)
    assert folder_state("orders", f"Done-{run}") == (1, 0)


def test_an_ack_after_the_folder_was_rebuilt_touches_nothing(tmp_path: Path, run: str) -> None:
    send_mails(tmp_path, run, 1)
    source = build_source(mailbox("orders", done_folder=f"Done-{run}"))
    [item] = poll_until(source, 1)
    uid = item.ref.partition(":")[2]
    source.ack(Incoming(raw=item.raw, connector=item.connector, ref=f"1:{uid}"), ok=True)
    assert folder_state("orders", "INBOX") == (1, 1)
    assert folder_state("orders", f"Done-{run}") == (0, 0)


def test_a_wrong_password_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_GREENMAIL_PW", "wrong")
    with pytest.raises(ConnectorError, match="IMAP 127.0.0.1") as error:
        build_source(mailbox("orders")).poll()
    assert "wrong" not in str(error.value)


def test_starttls_checks_the_certificate() -> None:
    """GreenMail's certificate is self-signed and names no host: a verifying client must refuse it."""
    with pytest.raises(ConnectorError, match="CERTIFICATE_VERIFY_FAILED"):
        build_source(mailbox("orders", starttls=True)).poll()
    with pytest.raises(ConnectorError, match="CERTIFICATE_VERIFY_FAILED"):
        send_reply(smtp(security="starttls"), to="customer@acme.example", subject="s", text="t", in_reply_to=None)


@pytest.mark.parametrize("login", ["password", "xoauth2"])
def test_send_reply_reaches_the_customer(run: str, login: str) -> None:
    defn = smtp()
    if login == "xoauth2":
        defn = defn.model_copy(update={"secret_env": {"oauth_token": "CD_TEST_GREENMAIL_TOKEN"}})
    send_reply(
        defn,
        to="Anna Müller <customer@acme.example>",
        subject=f"Re: Transportauftrag {run} – bestätigt",
        text="Guten Tag,\n\nIhr Auftrag CD-0042 ist bestätigt: Abholung in Köln am 10.12.2026.\n",
        in_reply_to="<4711.anna@acme.example>",
    )
    [item] = poll_until(build_source(mailbox("customer")), 1)
    mail = parse_mime(item.raw)[0]
    assert mail.subject == f"Re: Transportauftrag {run} – bestätigt"
    assert mail.sender == f"Orders Desk <{ORDERS}>"
    assert mail.to == ["Anna Müller <customer@acme.example>"]
    assert mail.in_reply_to == "<4711.anna@acme.example>"
    assert mail.references == ["<4711.anna@acme.example>"]
    assert mail.message_id and mail.message_id.endswith("@desk.example>")
    assert "Ihr Auftrag CD-0042 ist bestätigt" in mail.body
