"""Turn an approved order into the files a client's TMS imports.

``build_context`` gathers, once, everything an output may print; every renderer reads only that
context, so a stored order renders again the same way. Beyond the documented keys it carries what
lets a renderer work without the profile: ``roles`` (role to field key) and, on each ``fields``
entry, the field's ``role`` and its ``fill`` names.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from contextdesk.fieldtypes import canonical
from contextdesk.render import basic, custom, iftmin, tms_xml
from contextdesk.render.custom import TemplateProblem
from contextdesk.types import Evidence, FieldDef, Mail, OutputDef, Profile

Context = dict[str, Any]

EXTENSIONS: dict[str, str] = {"json": "json", "csv": "csv", "tms_xml": "xml", "iftmin": "edi", "jinja": "txt"}
MEDIA_TYPES: dict[str, str] = {
    "json": "application/json",
    "csv": "text/csv",
    "xml": "application/xml",
    "edi": "application/edifact",
    "txt": "text/plain",
    "html": "text/html",
}
_UNSAFE_NAME = re.compile(r'[\x00-\x1f<>:"/\\|?*]+')


@dataclass
class RenderedFile:
    filename: str
    media_type: str
    content: str


def build_context(
    profile: Profile,
    values: BaseModel | dict[str, Any],
    *,
    directories: dict[str, list[dict[str, Any]]],
    order_no: str,
    mail: Mail | None = None,
    evidence: dict[str, Evidence] | None = None,
    now: datetime | None = None,
) -> Context:
    """Everything an output may print. ``values`` is the typed order or its JSON form."""
    if not order_no:
        raise ValueError("an order is rendered under its number")
    now = now or datetime.now(UTC)
    if now.tzinfo is None:
        raise ValueError("now must carry its time zone")
    data = values.model_dump() if isinstance(values, BaseModel) else values
    typed = profile.order_model().model_validate(data)
    order = {f.key: getattr(typed, f.key) for f in profile.fields}
    evidence = evidence or {}
    fields: dict[str, dict[str, Any]] = {}
    for f in profile.fields:
        ev = evidence.get(f.key)
        fields[f.key] = {
            "label": f.label,
            "group": f.group,
            "type": f.type,
            "role": f.role,
            "fill": list(f.fill),
            "source": ev.source if ev is not None else None,
            "quote": ev.quote if ev is not None else "",
            "past_orders": list(ev.past_orders) if ev is not None else [],
        }
    return {
        "order": order,
        "values": {key: canonical(value) for key, value in order.items()},
        "by_role": {f.role: order[f.key] for f in profile.fields if f.role},
        "roles": {f.role: f.key for f in profile.fields if f.role},
        "master": {
            f.key: _record(profile, f, order[f.key], directories) for f in profile.fields if f.type == "code" and f.fill
        },
        "fields": fields,
        "extra": [(f.key, f.label, canonical(order[f.key])) for f in profile.fields if not f.role],
        "mail": None
        if mail is None
        else {
            "sender": mail.sender,
            "subject": mail.subject,
            "received_at": mail.received_at,
            "message_id": mail.message_id,
        },
        "order_no": order_no,
        "now": now,
        "profile": {"name": profile.name, "version": profile.version},
    }


def _record(
    profile: Profile, field: FieldDef, code: Any, directories: dict[str, list[dict[str, Any]]]
) -> dict[str, str]:
    """The directory record of a code under the field's fill names; {} when the code is not there."""
    if code is None or field.table is None:
        return {}
    key = profile.table(field.table).key
    rows = [r for r in directories.get(field.table, []) if str(r.get(key, "")).casefold() == str(code).casefold()]
    if not rows:
        return {}
    row = next((r for r in rows if str(r.get(key)) == str(code)), rows[0])
    return {name: canonical(row.get(column)).strip() for name, column in field.fill.items()}


def render(output: OutputDef, context: Context, *, templates_dir: Path) -> RenderedFile:
    ext = EXTENSIONS[output.kind]
    filename = _filename(output.filename, context["order_no"], ext)
    match output.kind:
        case "json":
            content = basic.render_json(context)
        case "csv":
            content = basic.render_csv(context, output.options)
        case "tms_xml":
            content = tms_xml.render_tms_xml(context, output, templates_dir)
        case "iftmin":
            content = iftmin.render_iftmin(context, output.options)
        case "jinja":
            content = custom.render_jinja(context, output, templates_dir)
        case _:
            raise ValueError(f"no renderer for {output.kind!r}")
    if output.kind == "jinja":
        media_type = MEDIA_TYPES.get(filename.rpartition(".")[2].lower(), "text/plain")
    else:
        media_type = MEDIA_TYPES[ext]
    return RenderedFile(filename=filename, media_type=media_type, content=content)


def render_all(profile: Profile, context: Context, *, templates_dir: Path) -> list[RenderedFile]:
    """Every enabled output of the profile, in the profile's order."""
    return [render(output, context, templates_dir=templates_dir) for output in profile.outputs if output.enabled]


def _filename(pattern: str, order_no: str, ext: str) -> str:
    """One file name, never a path, whatever the pattern or the order number hold."""
    name = _UNSAFE_NAME.sub("_", pattern.replace("{order_no}", order_no).replace("{ext}", ext)).strip(" .")
    return name or _UNSAFE_NAME.sub("_", f"{order_no}.{ext}")


__all__ = ["Context", "RenderedFile", "TemplateProblem", "build_context", "render", "render_all"]
