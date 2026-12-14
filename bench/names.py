"""Run names in one place, so the runner, the scorer and the report agree."""

from __future__ import annotations

from sub_qperator.engine.prompt import PROMPT_VERSION


def desk_prefix(desk: str) -> str:
    return "" if desk == "desk-v1" else f"{desk.removeprefix('desk-')}-"


def run_id(arm: str, split: str, fmt: str, effort: str, rep: int, desk: str = "desk-v1") -> str:
    return f"{desk_prefix(desk)}{arm}-{split}-{fmt}-{effort}-r{rep}-p{PROMPT_VERSION}"
