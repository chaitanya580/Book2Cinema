"""Test configuration: isolated SQLite database, local storage and work dir per session; demo providers."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="b2c-test-"))
os.environ.update({
    "APP_ENV": "test", "APP_SECRET": "test-secret-for-the-test-suite-only",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_TMP / 'test.db'}"),
    "LOCAL_STORAGE_DIR": str(_TMP / "storage"), "WORK_DIR": str(_TMP / "work"),
    "AUTH_MODE": "local", "STORAGE_BACKEND": "local", "RUN_WORKER_IN_API": "false",
    "ANTHROPIC_API_KEY": "", "REPLICATE_API_TOKEN": "", "ELEVENLABS_API_KEY": "",
    "ADMIN_EMAILS": "admin@example.com", "PUBLIC_API_URL": "http://testserver", "BURN_SUBTITLES": "true",
})

from fastapi.testclient import TestClient  # noqa: E402

from app.core.ratelimit import limiter  # noqa: E402
from app.db.session import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.worker import process_one  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


@pytest.fixture(scope="session", autouse=True)
def _db() -> None:
    init_db()
    if not (SAMPLES / "elves_and_the_shoemaker.pdf").exists():
        import subprocess
        import sys
        subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "scripts" / "make_sample_books.py"),
                        str(SAMPLES)], check=True)


@pytest.fixture(autouse=True)
def _reset_limits() -> None:
    limiter.reset()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def run_jobs(max_jobs: int = 500) -> int:
    """Drain the queue synchronously (deferred jobs re-run once their run_after passes)."""
    import time
    n, idle = 0, 0
    while n < max_jobs:
        if process_one("test-worker"):
            n += 1
            idle = 0
        else:
            idle += 1
            if idle > 8:
                break
            time.sleep(0.5)
    return n


_counter = {"n": 0}


def signup(client: TestClient, email: str | None = None) -> dict:
    _counter["n"] += 1
    email = email or f"reader{_counter['n']}-{os.getpid()}@example.com"
    r = client.post("/api/auth/signup", json={"email": email, "password": "s3cret-pass", "display_name": "Reader"})
    assert r.status_code == 201, r.text
    data = r.json()
    return {"email": email, "token": data["access_token"], "headers": {"Authorization": f"Bearer {data['access_token']}"},
            "user": data["user"]}
