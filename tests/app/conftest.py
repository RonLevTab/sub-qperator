from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from appkit import TABLES, FakeClassifier, FakeClient, fake_client
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services
from sub_qperator.app.main import create_app
from sub_qperator.profile import load_profile
from sub_qperator.types import Profile

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def quiet_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No real key, no recorded answers, no built frontend: every test runs on its own fakes."""
    for name in ("SUBQ_API_KEY", "SUBQ_FREE", "SUB_QPERATOR_DEMO", "SUB_QPERATOR_DATA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SUB_QPERATOR_REPLAYS", str(tmp_path / "no-replays"))
    monkeypatch.setenv("SUB_QPERATOR_WEB", str(tmp_path / "no-web"))
    monkeypatch.setenv("SUB_QPERATOR_RESULTS", str(tmp_path / "no-results.json"))


@pytest.fixture(scope="session")
def profile() -> Profile:
    return load_profile(ROOT / "profiles" / "road-freight.yaml")


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    shutil.copytree(TABLES, data / "tables")
    return data


@pytest.fixture
def fake(profile: Profile) -> FakeClient:
    return fake_client(profile)


@pytest.fixture
def classifier() -> FakeClassifier:
    return FakeClassifier()


@pytest.fixture
def app(data_dir: Path, fake: FakeClient, classifier: FakeClassifier) -> FastAPI:
    return create_app(data_dir, client=fake, start_threads=False, classifier=classifier)


@pytest.fixture
def api(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


@pytest.fixture
def services(app: FastAPI) -> Services:
    return app.state.services
