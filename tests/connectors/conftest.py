"""Shared setup for the connector tests.

Tests marked ``mailserver`` talk to GreenMail on localhost (SMTP 3025, IMAP 3143) and are skipped when
it does not answer. Start it with ``docker compose -f compose.mailtest.yaml up -d``.
"""

from __future__ import annotations

import functools
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))  # connector_samples, whatever the import mode

GREENMAIL_HOST = "127.0.0.1"
SMTP_PORT = 3025
IMAP_PORT = 3143


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "mailserver: needs GreenMail on localhost:3025/3143 (docker compose -f compose.mailtest.yaml up -d); "
        "skipped when it does not answer",
    )


def _greets(port: int, greeting: bytes) -> bool:
    try:
        with socket.create_connection((GREENMAIL_HOST, port), timeout=2) as sock:
            sock.settimeout(2)
            return sock.recv(200).startswith(greeting)
    except OSError:
        return False


@functools.cache
def greenmail_up() -> bool:
    return _greets(IMAP_PORT, b"* OK") and _greets(SMTP_PORT, b"220")


@pytest.fixture(autouse=True)
def _needs_mailserver(request: pytest.FixtureRequest) -> None:
    if request.node.get_closest_marker("mailserver") and not greenmail_up():
        pytest.skip("GreenMail is not running on localhost:3025/3143 (docker compose -f compose.mailtest.yaml up -d)")
