"""Usage tracking, generated-asset persistence and the credit ledger (all idempotent)."""
from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import CreditTransaction, GeneratedAsset, Profile, UsageRecord
from app.providers.base import MediaResult, Usage
from app.storage import get_storage


class InsufficientCredits(Exception):
    pass


def record_usage(db: Session, *, user_id: uuid.UUID, usage: Usage | None, movie_id: uuid.UUID | None = None,
                 job_id: uuid.UUID | None = None, idempotency_key: str | None = None, success: bool = True) -> None:
    if usage is None:
        return
    if idempotency_key and db.scalar(select(UsageRecord.id).where(UsageRecord.idempotency_key == idempotency_key)):
        return
    db.add(UsageRecord(user_id=user_id, movie_id=movie_id, job_id=job_id, provider=usage.provider,
                       operation=usage.operation, model=usage.model, units=usage.units, unit_type=usage.unit_type,
                       cost_cents=usage.cost_cents, latency_ms=usage.latency_ms, success=success,
                       is_simulated=usage.is_simulated, idempotency_key=idempotency_key))
    db.flush()


def find_asset(db: Session, key: str) -> GeneratedAsset | None:
    asset = db.scalar(select(GeneratedAsset).where(GeneratedAsset.idempotency_key == key))
    if asset and get_storage().exists(asset.storage_path):
        return asset
    return None


def save_asset(db: Session, *, user_id: uuid.UUID, result: MediaResult, asset_type: str, key: str,
               storage_key: str, movie_id: uuid.UUID | None = None, scene_id: uuid.UUID | None = None,
               character_id: uuid.UUID | None = None, job_id: uuid.UUID | None = None, prompt: str | None = None,
               metadata: dict | None = None) -> GeneratedAsset:
    """Uploads the file, records the asset and its usage under one idempotency key."""
    path: Path = result.path
    suffix = path.suffix
    full_key = storage_key if storage_key.endswith(suffix) else storage_key + suffix
    get_storage().put_file(full_key, path, result.mime_type)
    existing = db.scalar(select(GeneratedAsset).where(GeneratedAsset.idempotency_key == key))
    if existing:  # re-upload after a crash between upload and commit
        existing.storage_path = full_key
        db.flush()
        return existing
    asset = GeneratedAsset(user_id=user_id, movie_id=movie_id, scene_id=scene_id, character_id=character_id,
                           job_id=job_id, asset_type=asset_type, storage_path=full_key, mime_type=result.mime_type,
                           size_bytes=path.stat().st_size, duration_sec=result.duration_sec,
                           provider=result.provider or result.usage.provider, model=result.model,
                           is_simulated=result.is_simulated or result.usage.is_simulated, prompt=prompt,
                           metadata_={**(metadata or {}), **result.metadata}, idempotency_key=key)
    db.add(asset)
    db.flush()
    record_usage(db, user_id=user_id, usage=result.usage, movie_id=movie_id, job_id=job_id,
                 idempotency_key=f"usage:{key}")
    return asset


# --------------------------------------------------------------------------- credits
def _apply(db: Session, *, user_id: uuid.UUID, amount: int, kind: str, key: str, movie_id: uuid.UUID | None,
           description: str) -> bool:
    if db.scalar(select(CreditTransaction.id).where(CreditTransaction.idempotency_key == key)):
        return False  # already applied
    if amount < 0:
        res = db.execute(update(Profile).where(Profile.id == user_id, Profile.credits_balance >= -amount)
                         .values(credits_balance=Profile.credits_balance + amount))
        if res.rowcount != 1:
            raise InsufficientCredits("Not enough credits for this production.")
    elif amount > 0:
        db.execute(update(Profile).where(Profile.id == user_id).values(credits_balance=Profile.credits_balance
                                                                       + amount))
    db.add(CreditTransaction(user_id=user_id, movie_id=movie_id, amount=amount, kind=kind, description=description,
                             idempotency_key=key))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return False
    return True


def grant(db: Session, user_id: uuid.UUID, amount: int, key: str, description: str) -> bool:
    return _apply(db, user_id=user_id, amount=amount, kind="grant", key=key, movie_id=None, description=description)


def hold(db: Session, user_id: uuid.UUID, movie_id: uuid.UUID, amount: int, key: str) -> bool:
    return _apply(db, user_id=user_id, amount=-amount, kind="hold", key=key, movie_id=movie_id,
                  description="Production hold (estimated cost)")


def refund(db: Session, user_id: uuid.UUID, movie_id: uuid.UUID, amount: int, key: str, description: str) -> bool:
    if amount <= 0:
        return False
    return _apply(db, user_id=user_id, amount=amount, kind="refund", key=key, movie_id=movie_id,
                  description=description)
