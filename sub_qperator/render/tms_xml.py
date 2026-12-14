"""The generic transport order XML, rendered from ``templates/tms-order.xml.j2``.

The template reaches a value by its role, ``v("pickup.date")``, and a party's directory record by
the role of its code, ``m("customer")``, so a profile with other field keys still maps. It runs in
the custom templates' sandbox with autoescape on; an output may name its own template instead.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sub_qperator.render.basic import option_on
from sub_qperator.render.custom import environment, render_template
from sub_qperator.types import OutputDef

TEMPLATE = "tms-order.xml.j2"


def render_tms_xml(context: dict[str, Any], output: OutputDef, templates_dir: Path) -> str:
    roles, values, master = context["roles"], context["values"], context["master"]

    def v(role: str) -> str:
        return values.get(roles.get(role, ""), "")

    def m(role: str) -> dict[str, str]:
        return master.get(roles.get(role, ""), {})

    provenance = [
        {"key": key, "source": f["source"], "past_orders": " ".join(f["past_orders"]), "quote": f["quote"]}
        for key, f in context["fields"].items()
        if f["source"] is not None
    ]
    variables = {
        **context,
        "options": dict(output.options),
        "v": v,
        "m": m,
        "created_at": context["now"].isoformat(timespec="seconds"),
        "extras": [(key, value) for key, _label, value in context["extra"] if value],
        "provenance": provenance if option_on(output.options, "provenance") else [],
    }
    return render_template(environment(templates_dir, xml=True), output.template or TEMPLATE, variables)
