"""The simplified IFTMIN, read back with a small EDIFACT reader that honours the release character."""

from __future__ import annotations

import re
from decimal import Decimal

from sub_qperator.render import build_context, render
from sub_qperator.render.iftmin import ascii_text
from sub_qperator.types import OutputDef

UNA = "UNA:+.? '"


def edi(context, templates, **options):
    return render(OutputDef(name="iftmin", kind="iftmin", options=options), context, templates_dir=templates)


def split(text: str, separator: str) -> list[str]:
    """Split on a separator the release character does not escape; the escapes stay in the parts."""
    parts, current, i = [], "", 0
    while i < len(text):
        if text[i] == "?":
            current += text[i : i + 2]
            i += 2
            continue
        if text[i] == separator:
            parts.append(current)
            current = ""
        else:
            current += text[i]
        i += 1
    parts.append(current)
    return parts


def segments(content: str) -> list[str]:
    assert content.startswith(UNA)
    *found, rest = split(content.removeprefix(UNA), "'")
    assert rest.strip() == ""
    return [s.strip("\n") for s in found]


def elements(segment: str) -> list[list[str]]:
    """A segment's data elements, each a list of its components, with the escapes taken out."""
    return [[re.sub(r"\?(.)", r"\1", c) for c in split(e, ":")] for e in split(segment, "+")]


def head(segment: str) -> str:
    """The tag, and for a party or a free text its qualifier: NAD+CZ, FTX+AAI."""
    tag, _, rest = segment.partition("+")
    return f"{tag}+{rest.split('+')[0]}" if tag in ("NAD", "FTX") else tag


def test_an_interchange_of_one_message_that_counts_its_segments(context, templates):
    file = edi(context, templates)
    assert (file.filename, file.media_type) == ("CD-000123.edi", "application/edifact")
    assert file.content.startswith(UNA + "\n")
    assert all(line.endswith("'") for line in file.content.splitlines())
    found = segments(file.content)
    tags = [s[:3] for s in found]
    assert (tags[0], tags[1], tags[-2], tags[-1]) == ("UNB", "UNH", "UNT", "UNZ")
    unh, unt = tags.index("UNH"), tags.index("UNT")
    assert elements(found[unt])[1:] == [[str(unt - unh + 1)], ["1"]]
    assert elements(found[unh])[1:] == [["1"], ["IFTMIN", "D", "96A", "UN"]]
    assert elements(found[0])[1:] == [["UNOC", "3"], ["SUB-QPERATOR"], ["TMS"], ["261212", "0930"], ["CD000123"]]
    assert elements(found[-1])[1:] == [["1"], ["CD000123"]]


def test_segments_follow_the_segment_table(context, templates):
    found = segments(edi(context, templates).content)
    assert [head(s) for s in found] == [
        "UNB", "UNH", "BGM", "DTM", "DTM", "DTM", *["FTX+AAI"] * 5, "RFF", "TDT",
        "NAD+CZ", "NAD+IV", "NAD+SF", "NAD+ST", "GID", "FTX+AAA", "MEA", "EQD", "UNT", "UNZ",
    ]  # fmt: skip
    assert found[2:6] == [
        "BGM+610+CD-000123+9",
        "DTM+137:202612120930:203",
        "DTM+200:202612140830:203",  # loading has a time
        "DTM+2:20261216:102",  # unloading has none
    ]
    assert "TDT+20++3" in found
    assert "NAD+IV+ACMEHQ::91++Acme Group Holding GmbH+Hohenzollernring 1+Koln++50672+DE" in found
    assert "GID+1+24:DRUM" in found
    assert "MEA+WT+G+KGM:4800" in found
    assert "EQD+TE++:::13.6 TAUTLINER" in found
    assert not any(s.startswith("MEA+AAE") for s in found)  # LTL, no loading metres


def test_release_characters_are_escaped(context, templates):
    content = edi(context, templates).content
    assert "RFF+CU:PO?+4711?:A??B?'C'" in content
    rff = next(s for s in segments(content) if s.startswith("RFF"))
    assert elements(rff) == [["RFF"], ["CU", "PO+4711:A?B'C"]]


def test_no_component_is_longer_than_35(context, order, templates):
    found = segments(edi(context, templates).content)
    for segment in found:
        assert all(len(c) <= 35 for element in elements(segment) for c in element), segment
    customer = next(s for s in found if s.startswith("NAD+CZ"))
    assert elements(customer)[4] == ['Acme Coatings & Sons "Benelux" Dist']
    goods = next(s for s in found if s.startswith("FTX+AAA"))
    assert len(elements(goods)[4]) == 2  # free text is split over components, not cut
    assert " ".join(elements(goods)[4]) == order["goods_description"]


def test_ascii_only(context, templates):
    content = edi(context, templates).content
    assert content.isascii()
    delivery = next(s for s in segments(content) if s.startswith("NAD+ST"))
    assert elements(delivery)[1:] == [
        ["ST"], ["S-CGN-07", "", "91"], [""], ["Lager Sud <Tor 3>"], ["Industriestrasse 12"], ["Koln"], [""],
        ["50829"], ["DE"],
    ]  # fmt: skip
    assert ascii_text("Straße – „Köln“ ’s ½ æ\xa0\t東京") == 'Strasse - "Koln" \'s 1?2 ae ??'


def test_loading_metres_when_there_are_some(make_context, order, templates):
    context = make_context({**order, "load_indicator": "FTL", "loading_meters": Decimal("13.6")})
    assert "MEA+AAE+LMT+MTR:13.6" in segments(edi(context, templates).content)


def test_free_text_carries_every_value_no_segment_does(make_context, roleless_profile, order, templates):
    context = make_context({**order, "incoterm": "DAP", "driver_note": None}, on=roleless_profile)
    found = segments(edi(context, templates).content)
    assert [s for s in found if s.startswith("FTX+AAI")] == [
        "FTX+AAI+++office_code=ANR",
        "FTX+AAI+++department_code=ROAD-EXP",
        "FTX+AAI+++load_indicator=LTL",
        "FTX+AAI+++load_reference=LOAD 77/12",
        "FTX+AAI+++product_group=CHEMICALS",
        "FTX+AAI+++incoterm=DAP",
    ]


def test_empty_values_leave_no_segment(profile, templates):
    context = build_context(profile, {"customer_code": "ACME99"}, directories={}, order_no="CD-7")
    found = segments(edi(context, templates, sender="DESK:01", recipient="TMS'X").content)
    assert [s.split("+")[0] for s in found] == ["UNB", "UNH", "BGM", "DTM", "TDT", "NAD", "UNT", "UNZ"]
    assert "NAD+CZ+ACME99::91" in found
    assert elements(found[0])[2:4] == [["DESK:01"], ["TMS'X"]]
    assert elements(found[-2])[1] == ["6"]
