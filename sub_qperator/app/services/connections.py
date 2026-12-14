"""The connectors: mail sources and delivery targets. Secrets stay in the environment; only their names show."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from sub_qperator.app.repositories.files import SetupFiles
from sub_qperator.app.schemas import ConnectorOut, ConnectorTest
from sub_qperator.app.services.ingest import PULL_KINDS
from sub_qperator.app.shared.errors import NotFound, unique_names
from sub_qperator.connectors import ConnectorError, MailSource, build_source
from sub_qperator.connectors.base import required_text, secret
from sub_qperator.types import ConnectorDef

HIDDEN = "********"
_SECRET_SETTING = re.compile(r"pass|secret|token|api_?key", re.IGNORECASE)


def _shown(defn: ConnectorDef) -> ConnectorOut:
    settings = {k: HIDDEN if _SECRET_SETTING.search(k) else v for k, v in defn.settings.items()}
    return ConnectorOut(
        kind=defn.kind, name=defn.name, enabled=defn.enabled, settings=settings, secret_env=defn.secret_env,
        secrets_set={key: bool(os.environ.get(env)) for key, env in defn.secret_env.items()},
        hook_path=f"/api/hooks/{defn.name}" if defn.kind == "webhook" else None,
    )


class Connections:
    def __init__(self, *, files: SetupFiles, build: Callable[[ConnectorDef], MailSource] = build_source) -> None:
        self.files = files
        self.build = build

    def all(self) -> list[ConnectorOut]:
        return [_shown(c) for c in self.files.connectors()]

    def put(self, connectors: list[ConnectorDef]) -> list[ConnectorOut]:
        unique_names([c.name for c in connectors], "Connector")
        old = {c.name: c for c in self.files.connectors()}
        self.files.save_connectors([_keep_hidden(c, old.get(c.name)) for c in connectors])
        return self.all()

    def test(self, name: str) -> ConnectorTest:
        """Poll a mailbox once without taking anything, or check a target is ready without sending."""
        defn = next((c for c in self.files.connectors() if c.name == name), None)
        if defn is None:
            raise NotFound(f"No connector named {name!r}.")
        try:
            return self._poll(defn) if defn.kind in PULL_KINDS else _ready(defn)
        except (ConnectorError, NotImplementedError, OSError, ValueError) as exc:
            return ConnectorTest(ok=False, detail=str(exc) or type(exc).__name__)

    def _poll(self, defn: ConnectorDef) -> ConnectorTest:
        source = self.build(defn)
        try:
            items = source.poll() or source.poll()  # a folder hands out a file once it stood still for two polls
        finally:
            close = getattr(source, "close", None)
            if callable(close):
                close()
        return ConnectorTest(ok=True, detail=f"Connected: {len(items)} message(s) waiting; none was taken.",
                             messages=len(items))


def _ready(defn: ConnectorDef) -> ConnectorTest:
    if defn.kind == "outbox":
        folder = Path(required_text(defn, "path")).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".sub-qperator-test-"):
            pass
        return ConnectorTest(ok=True, detail=f"The outbox {folder} is writable; nothing was delivered.")
    if defn.kind == "http":
        url = required_text(defn, "url")
        secret(defn, "signing_key")
        return ConnectorTest(ok=True, detail=f"Ready to post to {urlsplit(url).hostname}; nothing was sent.")
    if defn.kind == "smtp":
        host = required_text(defn, "host")
        required_text(defn, "from")
        return ConnectorTest(ok=True, detail=f"Ready to reply through {host}; nothing was sent.")
    missing = [env for env in defn.secret_env.values() if not os.environ.get(env)]
    if missing:
        return ConnectorTest(ok=False, detail=f"Not set in the environment: {', '.join(missing)}.")
    return ConnectorTest(ok=True, detail=f"Mail services post to /api/hooks/{defn.name}.")


def _keep_hidden(new: ConnectorDef, old: ConnectorDef | None) -> ConnectorDef:
    """A setting sent back hidden keeps its stored value."""
    kept = {k: (old.settings.get(k, v) if old and v == HIDDEN else v) for k, v in new.settings.items()}
    return new.model_copy(update={"settings": kept})
