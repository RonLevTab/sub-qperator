"""The web app's API types are generated from a committed OpenAPI snapshot, so the snapshot must be the app's."""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import FastAPI
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = ROOT / "web" / "src" / "api" / "openapi.json"
DEMO = ROOT / "web" / "public" / "demo"


def test_the_committed_contract_is_the_apps(app: FastAPI) -> None:
    committed = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert app.openapi() == committed, (
        "The API changed: run `uv run python -m scripts.openapi` and `npm run gen:types` (in web/)."
    )


def test_the_static_demo_reads_as_the_api_answers() -> None:
    spec = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    routes = [(re.compile("^" + "[^/]+".join(map(re.escape, re.split(r"\{[^}]+\}", path))) + "$"), ops["get"])
              for path, ops in spec["paths"].items() if "get" in ops]
    problems = []
    for api_path, file in json.loads((DEMO / "index.json").read_text(encoding="utf-8")).items():
        content = next(op for pattern, op in routes if pattern.match(api_path))["responses"]["200"]["content"]
        assert (DEMO / file).is_file(), api_path
        if "application/json" in content:
            schema = {**content["application/json"]["schema"], "components": spec["components"]}
            data = json.loads((DEMO / file).read_text(encoding="utf-8"))
            problems += [f"{api_path} {e.json_path}: {e.message}" for e in Draft202012Validator(schema).iter_errors(data)]
    assert not problems, problems[:10]
