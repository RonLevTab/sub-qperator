"""sub-qperator import-mailbox: JSONL or a folder of .eml files into the data folder's mailbox, sorted by date."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from appkit import eml

from sub_qperator import cli


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_env", lambda path: None)


def mailbox(data_dir: Path) -> list[dict]:
    path = data_dir / "mailbox" / "mailbox.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_jsonl_is_written_sorted_by_date(data_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    source = tmp_path / "in.jsonl"
    rows = [{"date": "2026-12-03", "from": "b@x.example", "subject": "B", "text": "Notice B"},
            {"date": "2026-11-01T08:00", "from": "a@x.example", "subject": "A", "text": "Notice Ä"}]
    source.write_text("\n".join(json.dumps(r) for r in rows) + "\n\n", encoding="utf-8")
    cli.main(["import-mailbox", str(source), "--data", str(data_dir)])
    assert mailbox(data_dir) == rows[::-1]
    assert "2 mails imported" in capsys.readouterr().out


@pytest.mark.parametrize("missing", ["date", "from", "text"])
def test_an_entry_without_a_field_is_refused(data_dir: Path, tmp_path: Path, missing: str):
    source = tmp_path / "in.jsonl"
    good = {"date": "2026-12-03", "from": "b@x.example", "subject": "B", "text": "Notice"}
    source.write_text(json.dumps(good) + "\n" + json.dumps({**good, missing: " "}) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        cli.main(["import-mailbox", str(source), "--data", str(data_dir)])
    assert "[2]" in str(exc.value.code)
    assert not (data_dir / "mailbox" / "mailbox.jsonl").exists()


def test_a_folder_of_eml_files(data_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    folder = tmp_path / "eml"
    folder.mkdir()
    (folder / "a.eml").write_bytes(eml(subject="Later", body="Second notice", message_id="<a@x>")
                                   .replace(b"07 Dec 2026", b"09 Dec 2026"))
    (folder / "b.eml").write_bytes(eml(subject="Earlier", body="First notice", message_id="<b@x>",
                                       attachments=(("rules.txt", "text/plain", b"Mega trailers only."),)))
    (folder / "skip.txt").write_text("not a mail", encoding="utf-8")
    cli.main(["import-mailbox", str(folder), "--data", str(data_dir)])
    got = mailbox(data_dir)
    assert [e["subject"] for e in got] == ["Earlier", "Later"]
    assert got[0]["date"] == "2026-12-07T09:14+01:00" and "jan.peeters@acme.example" in got[0]["from"]
    assert got[0]["text"].startswith("First notice")
    assert "=== Attachment: rules.txt ===\nMega trailers only." in got[0]["text"]
    assert "2 mails imported" in capsys.readouterr().out
