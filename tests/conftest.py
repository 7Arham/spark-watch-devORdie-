"""Shared pytest fixtures providing a fast, isolated migrated & seeded SQLite database per test."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.data_generator import seed_demo_workspace
from app.database import get_session_factory, reset_engine_cache
from app.main import app
from scripts.upgrade_schema import upgrade_database_schema

TEST_PASSWORD = "SparkWatchTestPassword!2026"


@pytest.fixture(scope="session")
def _template_seeded_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build and seed a single migrated SQLite database once per test session, then copy per test for isolation + speed."""
    base_dir = tmp_path_factory.mktemp("spark_template")
    db_file = base_dir / "template.db"
    url = f"sqlite:///{db_file.as_posix()}"
    import os

    prev = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    reset_engine_cache()
    try:
        upgrade_database_schema(url)
        db = get_session_factory()()
        try:
            seed_demo_workspace(db, TEST_PASSWORD, days=21, seed=42)
        finally:
            db.close()
    finally:
        reset_engine_cache()
        if prev is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prev
    return db_file


@pytest.fixture()
def seeded_client(_template_seeded_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_spark_watch.db"
    shutil.copy2(_template_seeded_db, db_file)
    url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("SPARK_ALLOW_IFRAME", "0")
    reset_engine_cache()

    with TestClient(app) as client:
        yield client
    reset_engine_cache()


def auth_headers(client: TestClient, email: str, password: str = TEST_PASSWORD) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, f"Login failed for {email}: {resp.text}"
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}
