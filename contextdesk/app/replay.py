"""Recorded answers, keyed by the sha256 of the mail block, so the app runs with no API key."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from contextdesk.engine.client import RawAnswer
from contextdesk.engine.prompt import mail_block
from contextdesk.engine.triage import Classifier, Triage, state_of
from contextdesk.mail import parse_mime
from contextdesk.types import Mail

MAIL_END = "\nMAIL>>>"
ASK = "Fill the order for this mail."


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


def key_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _last_text(messages: list[dict[str, Any]]) -> str:
    content = messages[-1]["content"]
    if isinstance(content, str):
        return content
    return next((part["text"] for part in content if part.get("type") == "text"), "")


def _plain_block(text: str) -> str:
    """The mail block without a previous reading or an operator's note."""
    end = text.find(MAIL_END)
    return text[: end + len(MAIL_END)] + "\n\n" + ASK if end >= 0 else text


class ReplayClient:
    """An ``LLMClient`` that answers from recorded readings."""

    model = "replay"

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def count(self) -> int:
        return sum(1 for _ in self.folder.glob("*.json")) if self.folder.is_dir() else 0

    def complete(self, messages: list[dict[str, Any]], *, response_format: dict[str, Any] | None, effort: str,
                 max_tokens: int, cache_key: str | None, metadata: dict[str, str] | None = None) -> RawAnswer:
        text = _last_text(messages)
        record = self._find(key_of(text)) or self._find(key_of(_plain_block(text)))
        if record is None:
            return RawAnswer(None, None, None, {}, 0, 1, self.model, error="No recorded reading for this mail.",
                             extra={"replayed": True})
        return RawAnswer(record.content, record.reasoning, record.finish_reason, record.usage, record.latency_ms,
                         record.attempts, record.model, extra={"replayed": True, "run_id": record.run_id})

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
    """Turn a benchmark run's stored answers into replay records, one per ``.eml`` of ``mails``."""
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
        extraction = json.loads(answer.read_text(encoding="utf-8")).get("extraction", {})
        usage = extraction.get("usage") or {}
        if extraction.get("error") or not extraction.get("raw"):
            report.skipped += 1
            continue
        key = key_of(mail_block(mail))
        record = ReplayRecord(
            key=key, mail_id=eml.stem, run_id=run.name, content=extraction["raw"],
            reasoning=extraction.get("reasoning"), finish_reason=usage.get("finish_reason"),
            usage={k: int(usage.get(k) or 0) for k in ("prompt_tokens", "cached_tokens", "completion_tokens",
                                                       "reasoning_tokens")},
            latency_ms=int(usage.get("latency_ms") or 0), attempts=int(usage.get("attempts") or 1),
            model=(extraction.get("request") or {}).get("model") or "subq-savant",
        )
        _save(out / f"{key}.json", record.model_dump_json(indent=1))
        report.written += 1
    return report


def _save(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
