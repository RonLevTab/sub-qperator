from __future__ import annotations

import pytest

from sub_qperator.quotes import find_quote, ref_shape

TEXT = "Hello desk,\nGross   weight:\n24.000 KG please.\nPO 4500012345"


@pytest.mark.parametrize(
    ("quote", "span_text"),
    [
        ("24.000 kg", "24.000 KG"),
        ("gross weight: 24.000 kg", "Gross   weight:\n24.000 KG"),
        ('"gross weight: 24.000 kg."', "Gross   weight:\n24.000 KG"),
        ("“PO 4500012345”", "PO 4500012345"),
        ("  hello DESK ", "Hello desk"),
    ],
)
def test_find_quote_returns_original_span(quote: str, span_text: str) -> None:
    span = find_quote(quote, TEXT)
    assert span is not None
    assert TEXT[span[0]:span[1]] == span_text


@pytest.mark.parametrize("quote", ["25.000 kg", "", "   ", '""', "..."])
def test_find_quote_absent_or_empty(quote: str) -> None:
    assert find_quote(quote, TEXT) is None


def test_find_quote_in_empty_text() -> None:
    assert find_quote("x", "") is None


@pytest.mark.parametrize(
    ("value", "shape"),
    [("PO-2025-0042", "AA-9999-9999"), ("4500012345", "9999999999"), (" ab 12 ", "AA 99"), ("", "")],
)
def test_ref_shape(value: str, shape: str) -> None:
    assert ref_shape(value) == shape
