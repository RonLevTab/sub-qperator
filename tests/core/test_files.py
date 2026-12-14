from __future__ import annotations

import os
from pathlib import Path

import pytest

from sub_qperator.files import safe_name, write_atomic


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("order 4711.pdf", "order 4711.pdf"),
        ("../../escape.xml", "_.._escape.xml"),
        ("a:b*c?.json", "a_b_c_.json"),
        ("CON", "_CON"),
        ("lpt1.txt", "_lpt1.txt"),
        ("  two   spaces .pdf. ", "two spaces .pdf"),
        ("tab\there.csv", "tab_here.csv"),
        ("", "fallback"),
        (None, "fallback"),
        ("///", "fallback"),
        (". .", "fallback"),
    ],
)
def test_safe_name(name: str | None, expected: str) -> None:
    assert safe_name(name, "fallback") == expected


def test_a_safe_name_is_at_most_200_characters() -> None:
    assert safe_name("x" * 300 + ".pdf", "f") == "x" * 200


def test_write_atomic_writes_and_replaces(tmp_path: Path) -> None:
    target = tmp_path / "new" / "order.xml"
    write_atomic(target, b"one")
    write_atomic(target, b"two")
    assert target.read_bytes() == b"two"
    assert [p.name for p in target.parent.iterdir()] == ["order.xml"]


def test_a_failed_write_leaves_the_old_file_and_no_temporary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "order.xml"
    target.write_bytes(b"old")

    def broken_replace(src: str, dst: str) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError, match="No space left"):
        write_atomic(target, b"new")
    assert target.read_bytes() == b"old"
    assert [p.name for p in tmp_path.iterdir()] == ["order.xml"]
