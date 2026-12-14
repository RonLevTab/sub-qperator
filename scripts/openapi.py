"""Writes the app's OpenAPI document to web/src/api/openapi.json, the contract the web app's API types come from.

    uv run python -m scripts.openapi
    cd web && npm run gen:types
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from sub_qperator.app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "web" / "src" / "api" / "openapi.json"


def main() -> None:
    # Built as the tests build it: no key, no recorded readings, no frontend, an empty data folder.
    for name in ("SUBQ_API_KEY", "SUBQ_FREE", "SUB_QPERATOR_DEMO", "SUB_QPERATOR_DATA"):
        os.environ.pop(name, None)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ.update(SUB_QPERATOR_REPLAYS=f"{tmp}/no-replays", SUB_QPERATOR_WEB=f"{tmp}/no-web",
                          SUB_QPERATOR_RESULTS=f"{tmp}/no-results.json")
        spec = create_app(Path(tmp) / "data", start_threads=False).openapi()
    SNAPSHOT.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {SNAPSHOT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
