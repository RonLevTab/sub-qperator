"""After approval: render, deliver and reply, each fail-soft and recorded, never undoing the approval."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from contextdesk.app.models import DeliveryRecord
from contextdesk.app.repositories.deliveries import DeliveryRepo
from contextdesk.app.repositories.files import SetupFiles, write_atomic
from contextdesk.app.schemas import DeliveryOut, OutputFile
from contextdesk.app.services.values import jsonable
from contextdesk.app.shared.errors import BadTemplate
from contextdesk.app.shared.logging import logger
from contextdesk.connectors import DeliveryResult, deliver, send_reply
from contextdesk.render import Context, RenderedFile, TemplateProblem, build_context, render, tms_xml
from contextdesk.types import ConnectorDef, Evidence, Mail, OutputDef, Profile

log = logger("delivery")

DELIVERY_KINDS = ("outbox", "http")
MANIFEST = "manifest.json"


def template_of(output: OutputDef) -> str | None:
    """The template file an output renders with, if it renders with one."""
    if output.kind == "tms_xml":
        return output.template or tms_xml.TEMPLATE
    return output.template if output.kind == "jinja" else None


class Delivery:
    def __init__(self, *, deliveries: DeliveryRepo, setup: SetupFiles,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.deliveries = deliveries
        self.setup = setup
        self.clock = clock

    def context(self, profile: Profile, values: dict[str, Any], *, order_no: str, mail: Mail | None,
                evidence: dict[str, Evidence], directories: dict[str, list[dict[str, Any]]]) -> Context:
        return build_context(profile, values, directories=directories, order_no=order_no, mail=mail,
                             evidence=evidence, now=self.clock())

    def render(self, output: OutputDef, context: Context, templates: Path | None = None) -> RenderedFile:
        try:
            return render(output, context, templates_dir=templates or self.setup.templates)
        except TemplateProblem as exc:
            raise BadTemplate(exc.message, exc.line) from exc
        except Exception as exc:  # a renderer's failure is the output's problem, said to the person
            raise BadTemplate(f"{output.name} could not be rendered: {type(exc).__name__}: {exc}") from exc

    def publish(self, profile: Profile, context: Context, *, order_id: int, mail: Mail,
                reply: bool) -> tuple[list[OutputFile], list[DeliveryOut]]:
        """Render every enabled output into ``outputs/<order_no>/``, deliver them, and reply if asked."""
        order_no = context["order_no"]
        files, outputs = self._write(profile, context, order_no)
        connectors = [c for c in self.setup.connectors() if c.enabled]
        payload = {key: jsonable(value) for key, value in context["order"].items()}
        results = [
            self._deliver(order_id, c.name, partial(deliver, c, files, order_no=order_no, payload=payload))
            for c in connectors
            if c.kind in DELIVERY_KINDS
        ]
        smtp = next((c for c in connectors if c.kind == "smtp"), None)
        if reply and smtp is not None:
            results.append(self._deliver(order_id, smtp.name, lambda: _reply(smtp, mail, order_no)))
        return outputs, results

    def _write(self, profile: Profile, context: Context, order_no: str) -> tuple[list[RenderedFile], list[OutputFile]]:
        files: list[RenderedFile] = []
        outputs: list[OutputFile] = []
        for output in (o for o in profile.outputs if o.enabled):
            try:
                rendered = self.render(output, context)
                write_atomic(self.setup.output(order_no, rendered.filename), rendered.content.encode("utf-8"))
            except (BadTemplate, OSError) as exc:
                problem = _problem(exc)
                outputs.append(OutputFile(name=output.name, filename="", error=problem))
                continue
            files.append(rendered)
            outputs.append(OutputFile(name=output.name, filename=rendered.filename))
        manifest = {o.name: o.filename for o in outputs if not o.error}
        write_atomic(self.setup.output(order_no, MANIFEST), json.dumps(manifest).encode("utf-8"))
        return files, outputs

    def stored(self, order_no: str, name: str) -> Path | None:
        """The file an approval wrote for one output, if it is still there."""
        manifest = self.setup.output(order_no, MANIFEST)
        filename = json.loads(manifest.read_text(encoding="utf-8")).get(name) if manifest.exists() else None
        path = self.setup.output(order_no, filename) if filename else None
        return path if path is not None and path.exists() else None

    def _deliver(self, order_id: int, connector: str, send: Callable[[], DeliveryResult]) -> DeliveryOut:
        try:
            result = send()
        except Exception as exc:  # noqa: BLE001 - one failed target must not stop the others
            log.warning("delivery by %s failed: %s", connector, exc)
            result = DeliveryResult(False, connector, f"{type(exc).__name__}: {exc}"[:400])
        self.deliveries.add(DeliveryRecord(order_id=order_id, connector=connector, ok=result.ok, detail=result.detail,
                                           paths=result.paths, created_at=self.clock()))
        return DeliveryOut(connector=connector, ok=result.ok, detail=result.detail, paths=result.paths)


def _problem(exc: BadTemplate | OSError) -> str:
    if isinstance(exc, OSError):
        return f"could not be written: {exc}"
    return f"{exc.message} (line {exc.line})" if exc.line else exc.message


def _reply(smtp: ConnectorDef, mail: Mail, order_no: str) -> DeliveryResult:
    subject = mail.subject if mail.subject.lower().startswith("re:") else f"Re: {mail.subject}"
    send_reply(smtp, to=mail.sender, subject=subject, text=f"Order received, our ref {order_no}.",
               in_reply_to=mail.message_id)
    return DeliveryResult(True, mail.sender, f"replied to {mail.sender}")
