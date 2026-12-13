"""Background worker: ``python -m app.worker``.

Claims jobs from Postgres, runs the stage handler and records the outcome. Safe to run several
instances in parallel (SKIP LOCKED). Graceful shutdown on SIGTERM (Render sends it on deploy).
"""
from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time

from app.core.config import get_settings
from app.core.logging import configure_logging, log
from app.db.session import SessionLocal, init_db
from app.jobs import queue
from app.jobs.handlers import Defer, JobFailed, on_job_failed, run_job
from app.providers.base import PermanentProviderError, ProviderError, TransientProviderError, Usage
from app.services import ledger
from app.services.ffmpeg import FFmpegError

logger = logging.getLogger("b2c.worker")


def record_failed_call(db, job, err: ProviderError) -> None:  # noqa: ANN001
    """A failed provider call is recorded (cost 0, success=false) so success rates come from real calls."""
    try:
        ledger.record_usage(db, user_id=job.user_id, movie_id=job.movie_id, job_id=job.id, success=False,
                            usage=Usage(err.provider_name, job.job_type, None, 0, "calls", 0,
                                        is_simulated=err.provider_name == "demo"),
                            idempotency_key=f"fail:{job.id}:{job.retry_count}")
        db.commit()
    except Exception:  # noqa: BLE001 — bookkeeping must never mask the job failure itself
        db.rollback()
        logger.exception("could not record failed provider call")


def process_one(worker_id: str) -> bool:
    """Claim and run a single job. Returns True if a job was processed."""
    db = SessionLocal()
    try:
        job = queue.claim(db, worker_id)
        if job is None:
            return False
        try:
            result = run_job(db, job)
            db.refresh(job)
            if job.status == queue.PROCESSING:
                queue.complete(db, job, result)
        except Defer as d:
            db.rollback()
            queue.defer(db, job, d.seconds, d.message)
        except TransientProviderError as e:
            db.rollback()
            record_failed_call(db, job, e)
            if not queue.retry_or_fail(db, job, str(e)):
                on_job_failed(db, job)
        except (PermanentProviderError, FFmpegError) as e:
            db.rollback()
            if isinstance(e, PermanentProviderError) and not isinstance(e, JobFailed):
                record_failed_call(db, job, e)
            queue.fail(db, job, str(e))
            on_job_failed(db, job)
        except Exception as e:  # noqa: BLE001 — unexpected bug: fail visibly, never loop forever
            db.rollback()
            logger.exception("unexpected job error")
            queue.fail(db, job, f"Internal error ({e.__class__.__name__}). The team has been notified.")
            on_job_failed(db, job)
        return True
    finally:
        db.close()


class Worker:
    def __init__(self) -> None:
        self.id = f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident() % 10000}"
        self.stop = threading.Event()

    def run(self) -> None:
        s = get_settings()
        log(logger, logging.INFO, "worker started", worker=self.id)
        last_reap = 0.0
        while not self.stop.is_set():
            if time.monotonic() - last_reap > 60:
                db = SessionLocal()
                try:
                    n = queue.reap_stale(db)
                    if n:
                        log(logger, logging.WARNING, "recovered stale jobs", count=n)
                finally:
                    db.close()
                last_reap = time.monotonic()
            try:
                busy = process_one(self.id)
            except Exception:  # noqa: BLE001 (e.g. database briefly unavailable)
                logger.exception("worker loop error")
                busy = False
            if not busy:
                self.stop.wait(s.worker_poll_seconds)
        log(logger, logging.INFO, "worker stopped", worker=self.id)


def start_background_worker() -> Worker:
    w = Worker()
    threading.Thread(target=w.run, name="b2c-worker", daemon=True).start()
    return w


def main() -> None:
    s = get_settings()
    configure_logging(s.log_level)
    problems = s.validate_production()
    if problems:
        raise SystemExit("Invalid configuration: " + "; ".join(problems))
    init_db()
    w = Worker()
    signal.signal(signal.SIGTERM, lambda *_: w.stop.set())
    signal.signal(signal.SIGINT, lambda *_: w.stop.set())
    w.run()


if __name__ == "__main__":
    main()
