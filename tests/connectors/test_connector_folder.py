"""The folder source: a file is read once its size holds still, and ack moves it to done/ or failed/."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from connector_samples import SUBJECT, canonical_raw

from sub_qperator.connectors import Incoming, MailSource, build_source
from sub_qperator.connectors.folder import FolderSource
from sub_qperator.mail import parse_mime
from sub_qperator.types import ConnectorDef


def source(path: Path, **settings: object) -> FolderSource:
    built = build_source(ConnectorDef(kind="folder", name="drop", settings={"path": str(path), **settings}))
    assert isinstance(built, FolderSource)
    return built


def test_a_file_is_read_once_its_size_holds_still(tmp_path: Path) -> None:
    drop = source(tmp_path)
    assert isinstance(drop, MailSource)
    (tmp_path / "order-4711.eml").write_bytes(canonical_raw())
    assert drop.poll() == []  # seen once: it may still be growing
    [item] = drop.poll()
    assert (item.connector, item.ref) == ("drop", "order-4711.eml")
    assert parse_mime(item.raw)[0].subject == SUBJECT


def test_a_growing_file_waits(tmp_path: Path) -> None:
    drop = source(tmp_path)
    raw = canonical_raw()
    path = tmp_path / "order.eml"
    path.write_bytes(raw[:500])
    assert drop.poll() == []
    with path.open("ab") as handle:
        handle.write(raw[500:])
    assert drop.poll() == []
    [item] = drop.poll()
    assert item.raw == raw


def test_ack_moves_to_done_or_failed(tmp_path: Path) -> None:
    drop = source(tmp_path)
    (tmp_path / "a.eml").write_bytes(canonical_raw(subject="A"))
    (tmp_path / "b.eml").write_bytes(canonical_raw(subject="B"))
    drop.poll()
    first, second = drop.poll()
    drop.ack(first, ok=True)
    drop.ack(second, ok=False)
    assert (tmp_path / "done" / "a.eml").read_bytes() == canonical_raw(subject="A")
    assert (tmp_path / "failed" / "b.eml").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["done", "failed"]
    assert drop.poll() == [] and drop.poll() == []


def test_a_polled_file_is_not_handed_out_twice_before_its_ack(tmp_path: Path) -> None:
    drop = source(tmp_path)
    (tmp_path / "a.eml").write_bytes(canonical_raw())
    drop.poll()
    assert len(drop.poll()) == 1
    assert drop.poll() == []


def test_a_name_already_in_done_is_kept(tmp_path: Path) -> None:
    drop = source(tmp_path)
    (tmp_path / "done").mkdir()
    (tmp_path / "done" / "a.eml").write_bytes(b"earlier")
    (tmp_path / "a.eml").write_bytes(canonical_raw())
    drop.poll()
    [item] = drop.poll()
    drop.ack(item, ok=True)
    assert (tmp_path / "done" / "a.eml").read_bytes() == b"earlier"
    assert (tmp_path / "done" / "a.1.eml").read_bytes() == canonical_raw()


def test_plain_text_is_wrapped_and_headed_text_kept(tmp_path: Path) -> None:
    drop = source(tmp_path)
    (tmp_path / "Abholung Köln.txt").write_bytes("﻿Bitte 24 Paletten in Köln abholen.\nDanke".encode())
    (tmp_path / "headed.txt").write_bytes(b"From: anna@acme.example\nSubject: Auftrag 12\n\nBitte abholen.\n")
    drop.poll()
    mails = {item.ref: parse_mime(item.raw)[0] for item in drop.poll()}
    plain = mails["Abholung Köln.txt"]
    assert plain.subject == "Abholung Köln"
    assert "Bitte 24 Paletten in Köln abholen." in plain.body
    headed = mails["headed.txt"]
    assert (headed.sender, headed.subject, headed.body.strip()) == ("anna@acme.example", "Auftrag 12", "Bitte abholen.")


def test_a_note_that_starts_with_from_keeps_its_first_line(tmp_path: Path) -> None:
    drop = source(tmp_path)
    (tmp_path / "note.txt").write_bytes(b"From our side: 3 pallets ready on Friday.\n")
    drop.poll()
    [item] = drop.poll()
    assert "From our side: 3 pallets" in parse_mime(item.raw)[0].body


def test_other_files_are_left_alone(tmp_path: Path) -> None:
    drop = source(tmp_path)
    (tmp_path / ".partial.eml").write_bytes(canonical_raw())
    (tmp_path / "invoice.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "empty.eml").write_bytes(b"")
    (tmp_path / "sub.eml").mkdir()
    drop.poll()
    assert drop.poll() == []
    assert (tmp_path / "empty.eml").exists()


def test_a_poll_is_bounded_oldest_first(tmp_path: Path) -> None:
    drop = source(tmp_path, limit=2)
    for n in range(3):
        path = tmp_path / f"m{n}.eml"
        path.write_bytes(canonical_raw(subject=f"M{n}"))
        os.utime(path, ns=(1_700_000_000_000_000_000 + n, 1_700_000_000_000_000_000 + n))
    drop.poll()
    assert [i.ref for i in drop.poll()] == ["m0.eml", "m1.eml"]
    assert [i.ref for i in drop.poll()] == ["m2.eml"]


def test_an_oversized_file_goes_to_failed(tmp_path: Path) -> None:
    drop = source(tmp_path, max_bytes=1024)
    (tmp_path / "big.eml").write_bytes(canonical_raw())
    drop.poll()
    assert drop.poll() == []
    assert (tmp_path / "failed" / "big.eml").exists()


def test_custom_done_and_failed_folders(tmp_path: Path) -> None:
    drop = source(tmp_path / "in", done_folder="../processed", failed_folder="errors")
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "a.eml").write_bytes(canonical_raw())
    drop.poll()
    [item] = drop.poll()
    drop.ack(item, ok=True)
    assert (tmp_path / "processed" / "a.eml").exists()


def test_ack_refuses_a_path(tmp_path: Path) -> None:
    drop = source(tmp_path)
    with pytest.raises(ValueError):
        drop.ack(Incoming(raw=b"", connector="drop", ref="../escape.eml"), ok=True)


def test_ack_of_a_file_already_gone_is_quiet(tmp_path: Path) -> None:
    drop = source(tmp_path)
    drop.ack(Incoming(raw=b"", connector="drop", ref="gone.eml"), ok=True)
    assert not (tmp_path / "done" / "gone.eml").exists()
