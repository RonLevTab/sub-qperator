"""The web app's API types are generated from a committed OpenAPI snapshot, so the snapshot must be the app's."""

from __future__ import annotations

import json
from pathlib import Path

from appkit import SNAPSHOT, export_problems
from fastapi import FastAPI

DEMO = Path(__file__).resolve().parents[2] / "web" / "public" / "demo"


def test_the_committed_contract_is_the_apps(app: FastAPI) -> None:
    committed = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert app.openapi() == committed, (
        "The API changed: run `uv run python -m scripts.openapi` and `npm run gen:types` (in web/)."
    )


def test_the_static_demo_reads_as_the_api_answers() -> None:
    problems = export_problems(DEMO)
    assert not problems, problems[:10]
