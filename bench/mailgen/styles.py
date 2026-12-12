"""Mail styles: a short note, a formal mail, a transport form, a table, a forward, a warehouse, a reply chain."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from bench.mailgen.lexicon import Lexicon, Picker


@dataclass
class Leg:
    site: str = ""  # the place as written; "" = not stated
    when: str = ""  # the date as written (absolute, relative or vague); "" = not stated
    when_kind: str = ""  # absolute | relative | vague
    time: str = ""
    ref: str = ""
    ref_kind: str = ""  # pickup | release | delivery


@dataclass
class Content:
    """What the mail says about one order; every non-empty string is a surface that must appear verbatim."""

    load: Leg = field(default_factory=Leg)
    unload: Leg = field(default_factory=Leg)
    cref: str = ""
    goods: str = ""
    package: str = ""
    weight: str = ""
    ldm: str = ""
    equipment: str = ""
    li: str = ""
    deviation: str = ""  # equipment | fewer | half | groupage
    decoys: list[str] = field(default_factory=list)
    unload_open: bool = False


@dataclass
class Signature:
    name: str
    first: str
    company: str = ""
    street: str = ""
    city_line: str = ""
    country: str = ""
    phone: str = ""
    fax: str = ""
    vat: str = ""
    web: str = ""


DEVIATION_FIELD = {"equipment": "equipment", "fewer": "package", "half": "weight", "groupage": "li"}
LABELLED = (("load_site", "label_load_site"), ("load_date", "label_load_date"), ("load_time", "label_load_time"),
            ("load_ref", "label_load_reference"), ("unload_site", "label_unload_site"),
            ("unload_date", "label_unload_date"), ("unload_time", "label_unload_time"),
            ("unload_ref", "label_unload_reference"), ("goods", "label_goods"), ("package", "label_package"),
            ("weight", "label_weight"), ("ldm", "label_loading_meters"), ("equipment", "label_equipment"),
            ("li", "label_load_indicator"), ("cref", "label_customer_reference"))


def _values(c: Content) -> dict[str, str]:
    return {"load_site": c.load.site, "load_date": c.load.when, "load_time": c.load.time, "load_ref": c.load.ref,
            "unload_site": c.unload.site, "unload_date": c.unload.when, "unload_time": c.unload.time,
            "unload_ref": c.unload.ref, "goods": c.goods, "package": c.package, "weight": c.weight, "ldm": c.ldm,
            "equipment": c.equipment, "li": c.li, "cref": c.cref}


def sited(c: Content) -> Content:
    """The content without decoys, a leg with no site keeping only its reference (its sentence carries the rest)."""
    def keep(leg: Leg) -> Leg:
        return leg if leg.site else Leg(ref=leg.ref, ref_kind=leg.ref_kind)

    return Content(**{**c.__dict__, "load": keep(c.load), "unload": keep(c.unload), "decoys": []})


def labelled(c: Content, lex: Lexicon, pick: Picker) -> list[tuple[str, str]]:
    return [(pick(lex, label), value) for key, label in LABELLED if (value := _values(c)[key])]


def _tidy(text: str) -> str:
    return re.sub(r"\.\.+", ".", " ".join(text.split()).replace(" .", ".").replace(" ,", ","))


def leg_sentence(leg: Leg, lex: Lexicon, pick: Picker, unload: bool, when_of) -> str:
    kind = "unload" if unload else "load"
    when = when_of(lex, leg.when, leg.when_kind) if leg.when else ""
    time = f" {lex.calendar['time_prep']}{leg.time}" if leg.time else ""
    if leg.site:
        template = pick(lex, f"{kind}_line")
        return _tidy(template.format(load=leg.site, unload=leg.site, when=when, time=time))
    return _tidy(pick(lex, f"{kind}_usual").format(when=when, time=time))


def detail_sentences(c: Content, lex: Lexicon, pick: Picker) -> list[str]:
    out: list[str] = []
    skip = DEVIATION_FIELD.get(c.deviation, "")
    if c.deviation:
        out.append(pick(lex, f"dev_{c.deviation}").format(v=getattr(c, skip)))
    cargo = ", ".join(v for k, v in (("package", c.package), ("goods", c.goods), ("weight", c.weight)) if v and k != skip)
    if cargo:
        out.append(pick(lex, "cargo_line").format(cargo=cargo))
    if c.equipment and skip != "equipment":
        out.append(pick(lex, "equipment_line").format(v=c.equipment))
    if c.li and skip != "li":
        out.append(pick(lex, "li_line").format(v=c.li))
    if c.ldm:
        out.append(pick(lex, "ldm_line").format(v=c.ldm))
    return out


def ref_sentences(c: Content, lex: Lexicon, pick: Picker) -> list[str]:
    out: list[str] = []
    if c.load.ref:
        out.append(pick(lex, f"{c.load.ref_kind}_line").format(v=c.load.ref))
    if c.unload.ref:
        out.append(pick(lex, "delivery_line").format(v=c.unload.ref))
    if c.cref:
        out.append(pick(lex, "ref_line").format(v=c.cref))
    out += [pick(lex, "decoy").format(v=d) for d in c.decoys]
    return out


def signature_lines(sig: Signature, lex: Lexicon, pick: Picker, full: bool) -> list[str]:
    if not full:
        return [sig.first if pick.rng.random() < 0.5 else sig.name]
    lines = [sig.name, pick(lex, "role")]
    lines += [x for x in (sig.company, sig.street, sig.city_line, sig.country) if x]
    if sig.phone:
        lines.append(f"{pick(lex, 'sig_tel')} {sig.phone}")
    if sig.fax and pick.rng.random() < 0.3:
        lines.append(f"{pick(lex, 'sig_fax')} {sig.fax}")
    if sig.vat and pick.rng.random() < 0.4:
        lines.append(f"{pick(lex, 'sig_vat')} {sig.vat}")
    if sig.web and pick.rng.random() < 0.3:
        lines.append(sig.web)
    return lines


def short_note(c: Content, lex: Lexicon, pick: Picker, sig: Signature, when_of) -> list[str]:
    rng = pick.rng
    lines = [pick(lex, "greeting"), ""] if rng.random() < 0.6 else []
    legs = [leg_sentence(c.load, lex, pick, False, when_of), leg_sentence(c.unload, lex, pick, True, when_of)]
    lines += [" ".join(legs)] if rng.random() < 0.5 else legs
    lines += detail_sentences(c, lex, pick) + ref_sentences(c, lex, pick)
    if c.unload_open:
        lines.append(pick(lex, "unload_open"))
    if rng.random() < 0.5:
        lines.append(pick(lex, "closing"))
    lines += [""] + signature_lines(sig, lex, pick, full=False)
    if rng.random() < 0.3:
        lines += ["", pick(lex, "iphone")]
    return lines


def formal_mail(c: Content, lex: Lexicon, pick: Picker, sig: Signature, when_of) -> list[str]:
    rng = pick.rng
    lines = [pick(lex, "greeting_formal"), "", pick(lex, "intro"), ""]
    if not c.load.site:
        lines += [leg_sentence(c.load, lex, pick, False, when_of), ""]
    if not c.unload.site:
        lines += [leg_sentence(c.unload, lex, pick, True, when_of), ""]
    bullet = rng.choice(("- ", "• ", "* ", ""))
    lines += [f"{bullet}{label}: {value}" for label, value in labelled(sited(c), lex, pick)]
    if c.deviation:
        lines += ["", pick(lex, f"dev_{c.deviation}").format(v=getattr(c, DEVIATION_FIELD[c.deviation]))]
    if c.decoys:
        lines += [""] + [pick(lex, "decoy").format(v=d) for d in c.decoys]
    if c.unload_open:
        lines.append(pick(lex, "unload_open"))
    lines += ["", pick(lex, "closing"), "", pick(lex, "signoff")] + signature_lines(sig, lex, pick, full=True)
    if rng.random() < 0.7:
        lines += ["", pick(lex, "disclaimer")]
    return lines


def form_mail(c: Content, lex: Lexicon, pick: Picker, sig: Signature, when_of) -> list[str]:
    lines = [pick(lex, "form_title"), ""]
    for leg, unload in ((c.load, False), (c.unload, True)):
        if not leg.site:
            lines.append(leg_sentence(leg, lex, pick, unload, when_of))
    rows = labelled(sited(c), lex, pick)
    width = max(len(label) for label, _ in rows) + 1 if rows else 0
    lines += [f"{(label + ':').ljust(width)} {value}" for label, value in rows]
    if c.deviation:
        lines += ["", pick(lex, f"dev_{c.deviation}").format(v=getattr(c, DEVIATION_FIELD[c.deviation]))]
    if c.decoys:
        lines += [""] + [pick(lex, "decoy").format(v=d) for d in c.decoys]
    if c.unload_open:
        lines.append(pick(lex, "unload_open"))
    lines += ["", pick(lex, "signoff")] + signature_lines(sig, lex, pick, full=pick.rng.random() < 0.5)
    return lines


def table_mail(c: Content, lex: Lexicon, pick: Picker, sig: Signature, when_of) -> tuple[list[str], str]:
    rows = labelled(sited(c), lex, pick)
    widths = [max(len(label), len(value)) for label, value in rows]
    header = " | ".join(label.ljust(w) for (label, _), w in zip(rows, widths))
    values = " | ".join(value.ljust(w) for (_, value), w in zip(rows, widths))
    intro = [pick(lex, "greeting"), "", pick(lex, "intro"), ""]
    lines = intro + [header.rstrip(), "-" * len(header.rstrip()), values.rstrip()]
    tail: list[str] = []
    for leg, unload in ((c.load, False), (c.unload, True)):
        if not leg.site:
            tail.append(leg_sentence(leg, lex, pick, unload, when_of))
    if c.deviation:
        tail.append(pick(lex, f"dev_{c.deviation}").format(v=getattr(c, DEVIATION_FIELD[c.deviation])))
    tail += [pick(lex, "decoy").format(v=d) for d in c.decoys]
    if c.unload_open:
        tail.append(pick(lex, "unload_open"))
    sign = [pick(lex, "signoff")] + signature_lines(sig, lex, pick, full=True)
    lines += ([""] + tail if tail else []) + [""] + sign
    cells = "".join(f"<th>{html.escape(label)}</th>" for label, _ in rows)
    data = "".join(f"<td>{html.escape(value)}</td>" for _, value in rows)
    para = "\n".join(f"<p>{html.escape(x)}</p>" for x in tail)
    body = "\n".join([f"<html><body><p>{html.escape(intro[0])}</p>", f"<p>{html.escape(intro[2])}</p>",
                      f"<table border=\"1\" cellpadding=\"4\"><tr>{cells}</tr>", f"<tr>{data}</tr></table>", para,
                      f"<p>{'<br>'.join(html.escape(x) for x in sign)}</p></body></html>"])
    return lines, body


def as_html(lines: list[str]) -> str:
    paragraphs, current = [], []
    for line in lines + [""]:
        if line:
            current.append(html.escape(line))
        elif current:
            paragraphs.append("<p>" + "<br>".join(current) + "</p>")
            current = []
    return "\n".join(["<html><body>", *paragraphs, "</body></html>"])


def quote(lines: list[str]) -> list[str]:
    return [f"> {line}" if line else ">" for line in lines]


def body_lines(inner: str, c: Content, lex: Lexicon, pick: Picker, sig: Signature, when_of) -> tuple[list[str], str]:
    """The plain body of one inner style, and its html part ('' when it has none)."""
    if inner == "table":
        return table_mail(c, lex, pick, sig, when_of)
    if inner == "form":
        return form_mail(c, lex, pick, sig, when_of), ""
    if inner == "formal":
        lines = formal_mail(c, lex, pick, sig, when_of)
        return lines, as_html(lines) if pick.rng.random() < 0.4 else ""
    return short_note(c, lex, pick, sig, when_of), ""


def warehouse_mail(c: Content, lex: Lexicon, pick: Picker, sig: Signature, when_of, principal: str,
                   dock: str, hours: tuple[str, str] | None) -> list[str]:
    rng = pick.rng
    lines = [pick(lex, "greeting_formal"), ""]
    lines.append(pick(lex, "warehouse_named").format(principal=principal) if principal
                 else pick(lex, "warehouse_unnamed"))
    lines.append("")
    for leg, unload in ((c.load, False), (c.unload, True)):
        if not leg.site:
            lines.append(leg_sentence(leg, lex, pick, unload, when_of))
    lines += [f"- {label}: {value}" for label, value in labelled(sited(c), lex, pick)]
    if c.deviation:
        lines.append(pick(lex, f"dev_{c.deviation}").format(v=getattr(c, DEVIATION_FIELD[c.deviation])))
    lines.append("")
    if rng.random() < 0.6:
        lines.append(pick(lex, "dock_line").format(v=dock))
    if hours and rng.random() < 0.5:
        lines.append(pick(lex, "hours_line").format(open=hours[0], close=hours[1]))
    if rng.random() < 0.5:
        lines.append(pick(lex, "ppe_line"))
    if rng.random() < 0.4:
        lines.append(pick(lex, "announce_line"))
    lines += [pick(lex, "decoy").format(v=d) for d in c.decoys]
    if c.unload_open:
        lines.append(pick(lex, "unload_open"))
    lines += ["", pick(lex, "signoff")] + signature_lines(sig, lex, pick, full=True)
    if rng.random() < 0.5:
        lines += ["", pick(lex, "disclaimer")]
    return lines


def forward_wrap(inner: list[str], lex: Lexicon, pick: Picker, colleague: Signature, header: dict[str, str]) -> list[str]:
    note = [pick(lex, "forward_note"), "", colleague.first, ""]
    return note + pick(lex, "forward_header").format(**header).split("\n") + [""] + inner


def reply_wrap(intro: str, current: list[str], lex: Lexicon, pick: Picker, header: dict[str, str],
               old: list[str]) -> list[str]:
    head = pick(lex, "reply_header").format(**header).split("\n")
    return [intro, ""] + current + [""] + head + quote(old)


def quoted_below(lines: list[str], lex: Lexicon, pick: Picker, header: dict[str, str], old: list[str]) -> list[str]:
    """A message with the one it answers quoted below it."""
    return lines + [""] + pick(lex, "reply_header").format(**header).split("\n") + quote(old)


def subject_line(lex: Lexicon, pick: Picker, cref: str, route: tuple[str, str] | None) -> str:
    rng = pick.rng
    if cref and rng.random() < 0.6:
        return pick(lex, "subject_ref").format(ref=cref)
    if route and rng.random() < 0.5:
        return pick(lex, "subject_route").format(load=route[0], unload=route[1])
    return pick(lex, "subject_plain")


def quote_request(c: Content, lex: Lexicon, pick: Picker, sig: Signature, when_of) -> list[str]:
    lines = [pick(lex, "greeting"), "", pick(lex, "quote_request"),
             leg_sentence(c.load, lex, pick, False, when_of), leg_sentence(c.unload, lex, pick, True, when_of)]
    lines += detail_sentences(c, lex, pick)
    return lines + ["", pick(lex, "signoff")] + signature_lines(sig, lex, pick, full=False)


def rate_reply(lex: Lexicon, pick: Picker, price: str, colleague: Signature, desk: str) -> list[str]:
    return [pick(lex, "greeting"), "", pick(lex, "rate_reply").format(price=price), "", pick(lex, "signoff"),
            colleague.name, desk]


def booking(c: Content, lex: Lexicon, pick: Picker, sig: Signature) -> list[str]:
    lines = [pick(lex, "booking_ok"), ""]
    lines += [f"- {label}: {value}" for label, value in labelled(c, lex, pick)]
    lines += [pick(lex, "decoy").format(v=d) for d in c.decoys]
    if c.unload_open:
        lines.append(pick(lex, "unload_open"))
    return lines + ["", pick(lex, "closing"), "", pick(lex, "signoff")] + signature_lines(sig, lex, pick, full=True)


def list_mail(intro: list[str], table: list[str], close: str, lex: Lexicon, pick: Picker, sig: Signature) -> list[str]:
    lines = [pick(lex, "greeting"), "", *intro, ""]
    lines += [*table, ""] if table else []
    return lines + [close, "", pick(lex, "signoff")] + signature_lines(sig, lex, pick, full=True)
