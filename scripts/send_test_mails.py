"""Send .eml files to a mailbox by SMTP: fill a test mailbox for the IMAP connector.

    docker compose -f compose.mailtest.yaml up -d
    uv run python scripts/send_test_mails.py --smtp localhost:3025 --to orders@desk.example a.eml b.eml

Each file goes as it is (line endings made CRLF), from its own From address unless --from is given.
Use it against a test server such as GreenMail; for a real server add --starttls and --user, with the
password in the environment variable --password-env names.
"""

from __future__ import annotations

import argparse
import os
import re
import smtplib
import ssl
import sys
from email.parser import BytesHeaderParser
from email.policy import compat32
from email.utils import parseaddr
from pathlib import Path


def envelope_sender(raw: bytes, fallback: str) -> str:
    headers = BytesHeaderParser(policy=compat32).parsebytes(raw)
    address = parseaddr(str(headers.get("From", "")))[1]
    return address if "@" in address else fallback


def send(
    host: str,
    port: int,
    recipients: list[str],
    files: list[Path],
    *,
    sender: str | None = None,
    starttls: bool = False,
    user: str | None = None,
    password: str | None = None,
    timeout: int = 20,
) -> int:
    sent = 0
    with smtplib.SMTP(host, port, timeout=timeout) as smtp:
        if starttls:
            smtp.starttls(context=ssl.create_default_context())
        if user:
            smtp.login(user, password or "")
        for path in files:
            raw = path.read_bytes().removeprefix(b"\xef\xbb\xbf")
            raw = re.sub(rb"\r?\n", b"\r\n", raw)
            smtp.sendmail(sender or envelope_sender(raw, "sender@example.com"), recipients, raw)
            print(f"sent {path.name} to {', '.join(recipients)}")
            sent += 1
    return sent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--smtp", default="localhost:3025", help="host:port of the SMTP server (default localhost:3025)"
    )
    parser.add_argument("--to", required=True, action="append", help="recipient address (repeat for more)")
    parser.add_argument("--from", dest="sender", help="envelope sender (default: each file's From address)")
    parser.add_argument("--starttls", action="store_true", help="upgrade the connection with STARTTLS")
    parser.add_argument("--user", help="SMTP login")
    parser.add_argument("--password-env", help="environment variable that holds the SMTP password")
    parser.add_argument("files", nargs="+", type=Path, help=".eml files to send")
    args = parser.parse_args(argv)

    host, _, port = args.smtp.rpartition(":")
    if not host or not port.isdigit():
        parser.error("--smtp must be host:port")
    missing = [str(p) for p in args.files if not p.is_file()]
    if missing:
        parser.error(f"not a file: {', '.join(missing)}")
    password = os.environ.get(args.password_env, "") if args.password_env else None
    if args.password_env and not password:
        parser.error(f"environment variable {args.password_env} is not set")
    try:
        send(
            host,
            int(port),
            args.to,
            args.files,
            sender=args.sender,
            starttls=args.starttls,
            user=args.user,
            password=password,
        )
    except (smtplib.SMTPException, OSError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
