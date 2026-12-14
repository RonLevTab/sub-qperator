"""Recorded answers, keyed by the sha256 of the mail's text, so the app runs with no API key."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from sub_qperator.engine.changes import question
from sub_qperator.engine.client import RawAnswer
from sub_qperator.engine.triage import Classifier, Triage, state_of
from sub_qperator.mail import parse_mime
from sub_qperator.types import Mail, Profile

MAIL_START, MAIL_END = "<<<MAIL\n", "\nMAIL>>>"


class ReplayRecord(BaseModel):
    key: str
    mail_id: str
    run_id: str
    content: str
    reasoning: str | None = None
    finish_reason: str | None = None
    usage: dict[str, int]
    latency_ms: int = 0
    attempts: int = 1
    model: str
    cache_key: str | None = None  # the recorded request's: the same key today means the same desk and prompt
    prompt_version: str | None = None


def key_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _mail_text(messages: list[dict[str, Any]]) -> str:
    """The mail's text inside the last message's markers; a note or a previous reading after it does not count."""
    content = messages[-1]["content"]
    text = content if isinstance(content, str) else next((p["text"] for p in content if p.get("type") == "text"), "")
    start = text.find(MAIL_START) + len(MAIL_START)
    end = text.find(MAIL_END, start)
    return text[start:end] if start >= len(MAIL_START) and end >= 0 else text


def _list_schema(raw: str) -> str:
    """An answer of the older one-order schema as the list of orders the engine reads now."""
    answer = json.loads(raw)
    if "orders" in answer:
        return raw
    summary = answer.pop("summary", "")
    return json.dumps({"summary": summary, "orders": [{**answer, "label": summary}]}, ensure_ascii=False)


class ReplayClient:
    """An ``LLMClient`` that answers from recorded readings."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        first = next(iter(sorted(folder.glob("*.json"))), None) if folder.is_dir() else None
        self.model = ReplayRecord.model_validate_json(first.read_text(encoding="utf-8")).model if first else "replay"

    def count(self) -> int:
        return sum(1 for _ in self.folder.glob("*.json")) if self.folder.is_dir() else 0

    def complete(self, messages: list[dict[str, Any]], *, response_format: dict[str, Any] | None, effort: str,
                 max_tokens: int, cache_key: str | None) -> RawAnswer:
        record = self._find(key_of(_mail_text(messages)))
        if record is None:
            return RawAnswer(model=self.model, error="No recorded reading for this mail.", extra={"replayed": True})
        return RawAnswer(content=record.content, reasoning=record.reasoning, finish_reason=record.finish_reason,
                         usage=record.usage, latency_ms=record.latency_ms, attempts=record.attempts,
                         model=record.model, extra={"replayed": True, "run_id": record.run_id})

    def record_for(self, text: str) -> ReplayRecord | None:
        """The recording for a mail's text, or a question's."""
        return self._find(key_of(text))

    def _find(self, key: str) -> ReplayRecord | None:
        path = self.folder / f"{key}.json"
        return ReplayRecord.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else None


class ReplayClassifier:
    """A ``Classifier`` that answers from recorded triage; a mail without one is read."""

    model = "replay"

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def count(self) -> int:
        return sum(1 for _ in self.folder.glob("*.json")) if self.folder.is_dir() else 0

    def classify(self, mail: Mail) -> Triage:
        path = self.folder / f"{key_of(state_of(mail))}.json"
        if path.exists():
            return Triage.model_validate_json(path.read_text(encoding="utf-8"))
        return Triage(decision="order", category="unrecorded", confidence=0.0, order_probability=1.0,
                      reason="No recorded triage for this mail, so it is read.", model=self.model)


@dataclass
class ImportReport:
    written: int = 0
    skipped: int = 0
    missing: int = 0
    triaged: int = 0


def import_replays(run: Path, mails: Path, out: Path, classifier: Classifier | None = None) -> ImportReport:
    """Turn a benchmark run's stored answers (``reading``, or the older ``extraction``) into replay records."""
    report = ImportReport()
    out.mkdir(parents=True, exist_ok=True)
    for eml in sorted(mails.glob("*.eml")):
        mail, _ = parse_mime(eml.read_bytes())
        if classifier is not None:
            _save(out / "triage" / f"{key_of(state_of(mail))}.json", classifier.classify(mail).model_dump_json(indent=1))
            report.triaged += 1
        answer = run / f"{eml.stem}.json"
        if not answer.exists():
            report.missing += 1
            continue
        stored = json.loads(answer.read_text(encoding="utf-8"))
        body = stored.get("reading") or stored.get("extraction") or {}
        usage = body.get("usage") or {}
        try:
            content = _list_schema(body["raw"]) if body.get("raw") and not body.get("error") else None
        except ValueError:
            content = None
        if content is None:
            report.skipped += 1
            continue
        key = key_of(mail.text())
        record = ReplayRecord(
            key=key, mail_id=eml.stem, run_id=run.name, content=content,
            reasoning=body.get("reasoning"), finish_reason=usage.get("finish_reason"),
            usage={k: int(usage.get(k) or 0) for k in ("prompt_tokens", "cached_tokens", "completion_tokens",
                                                       "reasoning_tokens")},
            latency_ms=int(usage.get("latency_ms") or 0), attempts=int(usage.get("attempts") or 1),
            model=(body.get("request") or {}).get("model") or "subq-savant",
            cache_key=(body.get("request") or {}).get("cache_key"),
            prompt_version=(body.get("request") or {}).get("prompt_version"),
        )
        _save(out / f"{key}.json", record.model_dump_json(indent=1))
        report.written += 1
    return report


def import_change_replays(run: Path, profile: Profile, out: Path) -> int:
    """A "What changed" run's answers as replay records, keyed by the question each answered."""
    written = 0
    for path in sorted(run.glob("*.json")):
        stored = json.loads(path.read_text(encoding="utf-8"))
        body, key = stored["report"], key_of(question(profile, stored["field"]))
        if not body.get("raw") or body.get("error"):
            continue
        usage = body.get("usage") or {}
        record = ReplayRecord(
            key=key, mail_id=f"changes:{stored['field']}", run_id=run.name, content=body["raw"],
            finish_reason=usage.get("finish_reason"),
            usage={k: int(usage.get(k) or 0) for k in ("prompt_tokens", "cached_tokens", "completion_tokens",
                                                       "reasoning_tokens")},
            latency_ms=int(usage.get("latency_ms") or 0), attempts=int(usage.get("attempts") or 1),
            model=(body.get("request") or {}).get("model") or "subq-savant",
            cache_key=(body.get("request") or {}).get("cache_key"),
            prompt_version=(body.get("request") or {}).get("prompt_version"),
        )
        _save(out / f"{key}.json", record.model_dump_json(indent=1))
        written += 1
    return written


def _save(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
