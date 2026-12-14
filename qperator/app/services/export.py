"""The read-only demo: what every page reads, as files under the API's own paths, for a static build."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic_core import to_jsonable_python

from qperator.app.models import FilePayload
from qperator.app.shared.errors import DomainError
from qperator.app.shared.logging import logger

if TYPE_CHECKING:
    from qperator.app.container import Services

log = logger("export")


class StaticExport:
    def __init__(self, out: Path, data: Path) -> None:
        self.out = out
        self.index: dict[str, str] = {}
        # a public page names no local folder: the data folder reads "data", the home folder "~"
        self.hidden = [(str(data), "data"), (data.as_posix(), "data"), (str(Path.home()), "~"),
                       (Path.home().as_posix(), "~")]

    def json(self, api_path: str, data: Any) -> None:
        text = json.dumps(self._scrub(to_jsonable_python(data)), ensure_ascii=False, indent=1)
        self._write(api_path, f"{api_path.strip('/')}.json", text.encode("utf-8"))

    def _scrub(self, value: Any) -> Any:
        if isinstance(value, str):
            for local, shown in self.hidden:
                value = value.replace(local, shown)
            return value
        if isinstance(value, list):
            return [self._scrub(v) for v in value]
        if isinstance(value, dict):
            return {k: self._scrub(v) for k, v in value.items()}
        return value

    def file(self, api_path: str, file: FilePayload) -> None:
        self._write(api_path, api_path.strip("/"), file.content)

    def _write(self, api_path: str, relative: str, data: bytes) -> None:
        path = self.out / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.index[api_path] = relative


def export_static(services: Services, out: Path, *, process: bool = False) -> dict[str, str]:
    """Write every page's data and each order's files; the index maps each API path to its file.
    With ``process``, every queued order is first taken through the worker."""
    s, export = services, StaticExport(out, services.config.data)
    if process:
        log.info("%d step(s) taken on the queue", s.worker.drain())
    export.json("/api/health", s.health.health())
    orders = s.queue.search(status=None, q=None, limit=100_000, offset=0)
    export.json("/api/orders", orders)
    for item in orders.items:
        detail = s.queue.detail(item.id)
        export.json(f"/api/orders/{item.id}", detail)
        for name in detail.outputs:
            try:
                export.file(f"/api/orders/{item.id}/outputs/{name}", s.queue.output(item.id, name))
            except DomainError:
                continue
        export.file(f"/api/mails/{detail.mail.id}/raw", s.queue.raw_mail(detail.mail.id))
        for a in detail.mail.attachments:
            export.file(f"/api/mails/{detail.mail.id}/attachments/{a.n}", s.queue.attachment(detail.mail.id, a.n))
    export.json("/api/profile", s.setup.profile())
    export.file("/api/profile.yaml", FilePayload("profile.yaml", "application/yaml", s.setup.profile_yaml().encode("utf-8")))
    tables = s.tables.all()
    export.json("/api/tables", tables)
    for table in (t for t in tables if t.exists):
        export.json(f"/api/tables/{table.name}/rows", s.tables.rows(table.name, None, 50))
    export.json("/api/connectors", s.connections.all())
    export.json("/api/outputs", s.setup.outputs())
    export.json("/api/templates", s.setup.templates())
    for name in s.setup.templates():
        export.json(f"/api/templates/{name}", s.setup.template(name))
    export.json("/api/settings", s.setup.settings())
    export.json("/api/usage", s.usage.summary())
    export.json("/api/results", s.results.summary())
    if not s.changes.latest().reports and s.changes.client is not None:
        s.changes.run()
    export.json("/api/changes", s.changes.latest())
    export.json("/api/notices", s.rules.out())
    (out / "index.json").write_bytes(json.dumps(export.index, indent=1).encode("utf-8"))
    return export.index
