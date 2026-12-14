"""The layer rules the README states: a pure core, and a benchmark that never imports the app."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORE = [ROOT / "sub_qperator" / p for p in ("engine", "render", "connectors")] + [
    ROOT / "sub_qperator" / f"{m}.py" for m in ("mail", "types", "fieldtypes", "profile", "desk")
]
NOT_IN_CORE = ("sub_qperator.app", "fastapi", "starlette", "uvicorn", "sqlite3")


def modules(path: Path) -> list[Path]:
    return sorted(path.rglob("*.py")) if path.is_dir() else [path]


def imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module)
    return found


def offending(path: Path, banned: tuple[str, ...]) -> list[str]:
    return sorted(m for m in imports(path) if any(m == b or m.startswith(f"{b}.") for b in banned))


@pytest.mark.parametrize("path", [m for p in CORE for m in modules(p)], ids=lambda p: str(p.relative_to(ROOT)))
def test_the_core_uses_no_web_framework_and_no_database(path: Path):
    assert offending(path, NOT_IN_CORE) == []


@pytest.mark.parametrize("path", modules(ROOT / "bench"), ids=lambda p: str(p.relative_to(ROOT)))
def test_the_benchmark_never_imports_the_app(path: Path):
    assert offending(path, ("sub_qperator.app",)) == []
