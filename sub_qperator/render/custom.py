"""Custom outputs: the person's own Jinja template, run in a sandbox.

A template sees the whole render context (``order``, ``values``, ``by_role``, ``roles``,
``master``, ``fields``, ``extra``, ``mail``, ``order_no``, ``now``, ``profile``) and the output's
``options``. ``{{ x }}`` prints None as nothing and dates, times and decimals in their canonical
form. Four filters help with file formats: ``xml``, ``edi``, ``csv`` and ``date(fmt)``.
Autoescape is off, since most custom formats are not XML; the option ``escape: xml`` turns it on.
"""

from __future__ import annotations

import re
import traceback
from datetime import datetime, time
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import (
    ChoiceLoader,
    FileSystemLoader,
    Template,
    TemplateNotFound,
    TemplateSyntaxError,
    Undefined,
    select_autoescape,
)
from jinja2.sandbox import ImmutableSandboxedEnvironment
from markupsafe import Markup, escape

from sub_qperator.fieldtypes import canonical
from sub_qperator.render.iftmin import release
from sub_qperator.types import OutputDef

BUILTIN_TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
# Characters XML 1.0 cannot carry, not even escaped.
_NOT_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\U0000D800-\U0000DFFF\U0000FFFE\U0000FFFF]")


class TemplateProblem(Exception):
    """A template that cannot be loaded or rendered, and the line of the template it failed on."""

    def __init__(self, line: int | None, message: str) -> None:
        super().__init__(f"line {line}: {message}" if line else message)
        self.line = line
        self.message = message


def printable(value: Any) -> Any:
    return value if isinstance(value, str) else canonical(value)


def _xml_printable(value: Any) -> Any:
    return value if isinstance(value, Markup) else _NOT_XML.sub("", printable(value))


def xml_filter(value: Any) -> Markup:
    return value if isinstance(value, Markup) else escape(_NOT_XML.sub("", printable(value)))


def edi_filter(value: Any) -> str:
    return release(printable(value))


def csv_filter(value: Any, delimiter: str = ",") -> str:
    """One CSV cell: quoted, its quotes doubled, when it holds the delimiter, a quote or a line break."""
    text = printable(value)
    if any(c in text for c in (delimiter, '"', "\n", "\r")):
        return '"' + text.replace('"', '""') + '"'
    return text


def date_filter(value: Any, fmt: str = "%Y-%m-%d") -> str:
    """A date, time or moment, or its ISO text, through ``strftime``; nothing for an empty value."""
    if value is None or isinstance(value, Undefined) or value == "":
        return ""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            value = time.fromisoformat(value)
    return value.strftime(fmt)


@lru_cache(maxsize=16)
def environment(templates_dir: Path, *, xml: bool) -> ImmutableSandboxedEnvironment:
    """The sandbox every template runs in: the person's folder first, then the templates that ship.
    With ``xml`` every value is escaped (whatever the template's name) and what XML cannot carry
    is dropped."""
    env = ImmutableSandboxedEnvironment(
        loader=ChoiceLoader([FileSystemLoader(templates_dir), FileSystemLoader(BUILTIN_TEMPLATES)]),
        autoescape=select_autoescape(("xml", "xml.j2"), default_for_string=True, default=True) if xml else False,
        finalize=_xml_printable if xml else printable,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters.update(xml=xml_filter, edi=edi_filter, csv=csv_filter, date=date_filter)
    return env


def render_template(env: ImmutableSandboxedEnvironment, name: str, variables: dict[str, Any]) -> str:
    try:
        template = env.get_template(name)
    except TemplateSyntaxError as exc:
        raise TemplateProblem(exc.lineno, exc.message or str(exc)) from exc
    except TemplateNotFound as exc:
        raise TemplateProblem(None, f"no template named {name!r}") from exc
    try:
        return template.render(variables)
    except TemplateSyntaxError as exc:
        raise TemplateProblem(exc.lineno, exc.message or str(exc)) from exc
    except Exception as exc:  # the person's template failed, however it did: say on which line
        raise TemplateProblem(_line(exc, template), f"{type(exc).__name__}: {exc}") from exc


def _line(exc: BaseException, template: Template) -> int | None:
    """Jinja rewrites a template's frames in the traceback to the template's own file and line."""
    lines = [n for frame, n in traceback.walk_tb(exc.__traceback__) if frame.f_code.co_filename == template.filename]
    return lines[-1] if lines else None


def render_jinja(context: dict[str, Any], output: OutputDef, templates_dir: Path) -> str:
    env = environment(templates_dir, xml=output.options.get("escape", "").strip().lower() == "xml")
    return render_template(env, output.template or "", {**context, "options": dict(output.options)})
