"""Custom outputs: the person's own template, run in a sandbox."""

from __future__ import annotations

import hashlib

import pytest
from jinja2.exceptions import SecurityError

from sub_qperator.render import TemplateProblem, render
from sub_qperator.types import OutputDef


def custom(template: str, *, filename: str = "{order_no}.{ext}", **options: str) -> OutputDef:
    return OutputDef(name="custom", kind="jinja", template=template, filename=filename, options=options)


def run(context, folder, source: str, **options: str) -> str:
    # One file per source: Jinja's cache tells a rewritten file by its time, which two quick writes may share.
    name = f"t-{hashlib.sha256(source.encode()).hexdigest()[:12]}.txt.j2"
    (folder / name).write_text(source, encoding="utf-8")
    return render(custom(name, **options), context, templates_dir=folder).content


def test_the_example_is_a_fixed_width_file(context, templates):
    file = render(custom("example-custom.txt.j2"), context, templates_dir=templates)
    assert (file.filename, file.media_type) == ("CD-000123.txt", "text/plain")
    lines = file.content.splitlines()
    assert [line[:3] for line in lines] == ["HDR", "CUS", "INV", "LOD", "UNL", "GDS"]
    assert all(len(line) == 120 for line in lines) and file.content.endswith("\n")
    assert lines[0][3:35] == "CD-000123".ljust(20) + "202612120930"
    assert lines[1][3:50] == "ACME01".ljust(12) + 'Acme Coatings & Sons "Benelux" Dist'  # cut to its 35 columns
    assert lines[2][95:118] == "Köln".ljust(23)
    assert lines[3][82:94] == "202612140830"  # loading day and time
    assert lines[4][82:94] == "20261216    "  # unloading has no time
    assert lines[5][3:23] == "   24DRUM       4800"


def test_the_example_is_found_from_any_templates_folder(context, tmp_path):
    assert render(custom("example-custom.txt.j2"), context, templates_dir=tmp_path).content.startswith("HDR")


def test_the_sandbox_prints_nothing_for_an_unsafe_attribute(context, tmp_path):
    assert run(context, tmp_path, "a{{ ''.__class__ }}b{{ order.__class__ }}c\n") == "abc\n"


def test_the_sandbox_refuses_to_go_further(context, tmp_path):
    with pytest.raises(TemplateProblem) as caught:
        run(context, tmp_path, "fine\n{{ ''.__class__.__mro__[1].__subclasses__() }}\n")
    assert caught.value.line == 2 and isinstance(caught.value.__cause__, SecurityError)
    with pytest.raises(TemplateProblem) as caught:
        run(context, tmp_path, "{{ values.update({'customer_code': 'X'}) }}\n")
    assert isinstance(caught.value.__cause__, SecurityError)
    assert context["values"]["customer_code"] == "ACME01"


def test_a_syntax_error_names_its_line(context, tmp_path):
    with pytest.raises(TemplateProblem) as caught:
        run(context, tmp_path, "one\ntwo\n{% if %}\nfour\n")
    assert caught.value.line == 3
    assert str(caught.value).startswith("line 3: ")


def test_a_runtime_error_names_its_line(context, tmp_path):
    with pytest.raises(TemplateProblem) as caught:
        run(context, tmp_path, "one\n{{ values.gross_weight_kg }}\n{{ 1 // 0 }}\n")
    assert caught.value.line == 3 and "ZeroDivisionError" in caught.value.message


def test_a_missing_template_is_a_problem_too(context, tmp_path):
    with pytest.raises(TemplateProblem, match="no template named") as caught:
        render(custom("absent.txt.j2"), context, templates_dir=tmp_path)
    assert caught.value.line is None


def test_the_filters(context, tmp_path):
    source = """\
{{ values.goods_description|xml }}
{{ values.customer_reference|edi }}
{{ values.goods_description|csv }}
{{ "a;b"|csv(";") }} {{ "a,b"|csv(";") }} {{ "plain"|csv }}
{{ order.load_date|date("%d.%m.%Y") }} {{ values.load_time|date("%H.%M") }} {{ now|date("%H:%M") }}
[{{ order.unload_time|date("%H%M") }}][{{ order.missing|date }}][{{ values.load_date|date }}]
"""
    assert run(context, tmp_path, source).splitlines() == [
        "Paint &amp; primer &lt;grade A&gt;, &#34;Rapid&#34; drums, it&#39;s 5+1: mixed lot",
        "PO?+4711?:A??B?'C",
        '"Paint & primer <grade A>, ""Rapid"" drums, it\'s 5+1: mixed lot"',
        '"a;b" a,b plain',
        "14.12.2026 08.30 09:30",
        "[][][2026-12-14]",
    ]


def test_values_print_canonically_and_none_as_nothing(context, tmp_path):
    source = "[{{ order.unload_time }}][{{ order.load_time }}][{{ order.load_date }}][{{ order.gross_weight_kg }}]\n"
    assert run(context, tmp_path, source) == "[][08:30][2026-12-14][4800]\n"


def test_autoescape_is_off_unless_the_output_asks_for_xml(context, tmp_path):
    source = "{{ values.goods_description }}|{{ options.escape }}\n"
    assert run(context, tmp_path, source).startswith('Paint & primer <grade A>, "Rapid"')
    assert run(context, tmp_path, source, escape="xml") == (
        "Paint &amp; primer &lt;grade A&gt;, &#34;Rapid&#34; drums, it&#39;s 5+1: mixed lot|xml\n"
    )


def test_the_media_type_follows_the_file_name(context, tmp_path):
    (tmp_path / "t.xml.j2").write_text("<order>{{ order_no }}</order>\n", encoding="utf-8")
    file = render(custom("t.xml.j2", filename="{order_no}.xml", escape="xml"), context, templates_dir=tmp_path)
    assert (file.filename, file.media_type, file.content) == (
        "CD-000123.xml",
        "application/xml",
        "<order>CD-000123</order>\n",
    )
