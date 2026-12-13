"""Postgres-only: concurrent workers never claim the same job (FOR UPDATE SKIP LOCKED).
Run with TEST_DATABASE_URL=postgresql://... (see TESTING.md)."""
from __future__ import annotations

import os
import threading
import uuid

import pytest

from app.db.session import SessionLocal
from app.jobs import queue
from tests.conftest import signup

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL", "").startswith("postgres"),
                                reason="needs Postgres")


def test_concurrent_claims_are_exclusive(client):
    acct = signup(client)
    uid = uuid.UUID(acct["user"]["id"])
    with SessionLocal() as db:
        for i in range(40):
            queue.enqueue(db, user_id=uid, job_type="noop", stage="test", idempotency_key=f"race:{uid}:{i}")
    claimed: list[uuid.UUID] = []
    lock = threading.Lock()

    def worker(n: int) -> None:
        while True:
            with SessionLocal() as db:
                job = queue.claim(db, f"w{n}")
                if job is None or not job.idempotency_key.startswith(f"race:{uid}"):
                    if job is not None:  # someone else's job: put it back
                        job.status = queue.PENDING
                        db.commit()
                    return
                with lock:
                    claimed.append(job.id)
                queue.complete(db, job)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(claimed) == 40 and len(set(claimed)) == 40
