"""Durable job queue backed by the ``generation_jobs`` table.

* enqueue is idempotent on ``idempotency_key`` (duplicate requests return the existing job);
* claim uses ``FOR UPDATE SKIP LOCKED`` on Postgres (safe with many workers) and an optimistic
  compare-and-set on SQLite (single worker dev/test);
* a heartbeat (``locked_at``) is refreshed on every progress update; ``reap_stale`` returns jobs
  from crashed workers to the queue;
* transient failures are retried with exponential backoff up to ``max_retries``.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import log
from app.db.models import GenerationJob

logger = logging.getLogger("b2c.queue")

PENDING, PROCESSING, COMPLETED, FAILED, CANCELLED = "PENDING", "PROCESSING", "COMPLETED", "FAILED", "CANCELLED"
ACTIVE = (PENDING, PROCESSING)


def now() -> datetime:
    return datetime.now(timezone.utc)


def enqueue(db: Session, *, user_id: uuid.UUID, job_type: str, stage: str, idempotency_key: str,
            book_id: uuid.UUID | None = None, movie_id: uuid.UUID | None = None, scene_id: uuid.UUID | None = None,
            parent_job_id: uuid.UUID | None = None, payload: dict | None = None, max_retries: int | None = None,
            delay_seconds: float = 0, commit: bool = True) -> GenerationJob:
    existing = db.scalar(select(GenerationJob).where(GenerationJob.idempotency_key == idempotency_key))
    if existing:
        return existing
    job = GenerationJob(user_id=user_id, job_type=job_type, stage=stage, idempotency_key=idempotency_key,
                        book_id=book_id, movie_id=movie_id, scene_id=scene_id, parent_job_id=parent_job_id,
                        payload=payload or {}, status=PENDING,
                        max_retries=get_settings().max_job_retries if max_retries is None else max_retries,
                        run_after=now() + timedelta(seconds=delay_seconds))
    db.add(job)
    try:
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(GenerationJob).where(GenerationJob.idempotency_key == idempotency_key))
        assert existing is not None
        return existing
    log(logger, logging.INFO, "job enqueued", job_id=str(job.id), job_type=job_type)
    return job


def claim(db: Session, worker_id: str) -> GenerationJob | None:
    ts = now()
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        job = db.scalar(select(GenerationJob)
                        .where(GenerationJob.status == PENDING, GenerationJob.run_after <= ts)
                        .order_by(GenerationJob.run_after, GenerationJob.created_at)
                        .limit(1).with_for_update(skip_locked=True))
        if job is None:
            db.rollback()
            return None
        job.status, job.locked_by, job.locked_at = PROCESSING, worker_id, ts
        job.started_at = job.started_at or ts
        db.commit()
        return job
    candidates = db.scalars(select(GenerationJob.id)
                            .where(GenerationJob.status == PENDING, GenerationJob.run_after <= ts)
                            .order_by(GenerationJob.run_after, GenerationJob.created_at).limit(5)).all()
    for jid in candidates:
        res = db.execute(update(GenerationJob)
                         .where(and_(GenerationJob.id == jid, GenerationJob.status == PENDING))
                         .values(status=PROCESSING, locked_by=worker_id, locked_at=ts))
        db.commit()
        if res.rowcount == 1:
            job = db.get(GenerationJob, jid)
            assert job is not None
            db.refresh(job)
            if job.started_at is None:
                job.started_at = ts
                db.commit()
            return job
    return None


def progress(db: Session, job: GenerationJob, pct: int, message: str | None = None) -> None:
    job.progress = max(0, min(100, int(pct)))
    if message:
        job.message = message[:500]
    job.locked_at = now()
    db.commit()


def complete(db: Session, job: GenerationJob, result: dict | None = None, message: str | None = None) -> None:
    job.status, job.progress, job.completed_at = COMPLETED, 100, now()
    job.result = result or {}
    job.message = message or job.message
    job.locked_by = None
    db.commit()
    log(logger, logging.INFO, "job completed", job_id=str(job.id), job_type=job.job_type)


def fail(db: Session, job: GenerationJob, error: str) -> None:
    job.status, job.completed_at, job.error_message, job.locked_by = FAILED, now(), error[:2000], None
    db.commit()
    log(logger, logging.ERROR, "job failed", job_id=str(job.id), job_type=job.job_type, error=error[:300])


def retry_or_fail(db: Session, job: GenerationJob, error: str) -> bool:
    """Returns True if the job was re-queued."""
    if job.retry_count >= job.max_retries:
        fail(db, job, f"{error} (gave up after {job.retry_count} retries)")
        return False
    job.retry_count += 1
    delay = min(600, 15 * (2 ** (job.retry_count - 1)))
    job.status, job.run_after, job.locked_by = PENDING, now() + timedelta(seconds=delay), None
    job.error_message = error[:2000]
    job.message = f"Temporary provider problem; retrying in {delay}s (attempt {job.retry_count}/{job.max_retries})"
    db.commit()
    log(logger, logging.WARNING, "job requeued", job_id=str(job.id), retry=job.retry_count, delay=delay)
    return True


def defer(db: Session, job: GenerationJob, seconds: float, message: str) -> None:
    """Waiting on dependencies; not a failure and not a retry."""
    job.status, job.run_after, job.locked_by, job.message = PENDING, now() + timedelta(seconds=seconds), None, message
    db.commit()


def reap_stale(db: Session) -> int:
    cutoff = now() - timedelta(seconds=get_settings().job_lock_timeout_seconds)
    res = db.execute(update(GenerationJob)
                     .where(GenerationJob.status == PROCESSING, GenerationJob.locked_at < cutoff)
                     .values(status=PENDING, locked_by=None, message="Recovered after worker interruption"))
    db.commit()
    return res.rowcount or 0


def cancel_movie_jobs(db: Session, movie_id: uuid.UUID) -> int:
    res = db.execute(update(GenerationJob)
                     .where(GenerationJob.movie_id == movie_id, GenerationJob.status == PENDING)
                     .values(status=CANCELLED, completed_at=now(), message="Cancelled by user"))
    db.commit()
    return res.rowcount or 0
