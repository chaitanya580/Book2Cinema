"""Administrator dashboard API (role-protected), copyright takedowns, system status and media."""
from __future__ import annotations

import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services.production_status import production_kind
from app.api import serializers as ser
from app.api.deps import admin_user, current_user
from app.core.config import get_settings
from app.core.ratelimit import client_ip, limiter
from app.db.models import (Book, CopyrightReport, GeneratedAsset, GenerationJob, Movie, MovieRender, Profile,
                           UsageRecord)
from app.db.session import get_db, ping
from app.jobs import queue
from app.providers.registry import check_providers, get_providers
from app.schemas.api import CopyrightReportIn
from app.services import ffmpeg, ledger
from app.storage import LocalStorage, get_storage, guess_mime, verify_local_signature

router = APIRouter(prefix="/api", tags=["admin & system"])


# --------------------------------------------------------------------------- system
@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    ping(db)
    return {"ok": True}


@router.get("/system/status")
def system_status() -> dict:
    s = get_settings()
    return {"auth_mode": s.auth_mode, "storage_backend": s.storage_backend, "ffmpeg": ffmpeg.available(),
            "limits": {"max_upload_mb": s.max_upload_mb, "max_scenes": s.max_scenes,
                       "max_regenerations_per_scene": s.max_regenerations_per_scene},
            "providers": get_providers().status()}


@router.get("/media/local/{key:path}", include_in_schema=False)
def local_media(key: str, exp: int, sig: str, download: str | None = None) -> FileResponse:
    """Serves private files for the local storage backend after verifying the HMAC signature."""
    storage = get_storage()
    if not isinstance(storage, LocalStorage):
        raise HTTPException(404)
    if not verify_local_signature(key, exp, download, sig):
        raise HTTPException(403, "This link has expired.")
    path: Path = storage.path_for(key)
    if not path.is_file():
        raise HTTPException(404)
    headers = {"Cache-Control": "private, max-age=600"}
    return FileResponse(path, media_type=guess_mime(str(path)), filename=download,
                        content_disposition_type="attachment" if download else "inline", headers=headers)


_voice_cache: dict[str, tuple[float, list[dict]]] = {}


@router.get("/voices")
def voices(user: Profile = Depends(current_user)) -> dict:
    """Voices available for characters and the narrator (the provider's library, or the demo voices)."""
    v = get_providers().voice
    key = v.describe()["provider"]
    hit = _voice_cache.get(key)
    if hit is None or time.monotonic() - hit[0] > 600:
        try:
            hit = (time.monotonic(), v.list_voices())
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"Could not load the voice list from the provider ({e.__class__.__name__}).") \
                from e
        _voice_cache[key] = hit
    return {"simulated": v.is_simulated, "provider": key, "default_narrator": getattr(v, "narrator", "narrator"),
            "voices": hit[1]}


@router.post("/admin/providers/check")
def providers_check(_: Profile = Depends(admin_user)) -> dict:
    """Authenticated no-cost request per configured provider: shows whether each key actually works."""
    p = get_providers()
    return {"status": p.status(), "checks": check_providers(p)}


# --------------------------------------------------------------------------- copyright
@router.post("/copyright/reports", status_code=201)
def file_report(body: CopyrightReportIn, request: Request, db: Session = Depends(get_db)) -> dict:
    limiter.check(f"copyright:{client_ip(request)}", 5, 3600)
    if not body.sworn_statement:
        raise HTTPException(400, "Please confirm the good-faith statement.")
    r = CopyrightReport(**body.model_dump())
    db.add(r)
    db.commit()
    return {"id": str(r.id), "status": r.status,
            "message": "Thank you. Our team reviews reports within 2 business days."}


# --------------------------------------------------------------------------- admin
@router.get("/admin/overview")
def overview(_: Profile = Depends(admin_user), db: Session = Depends(get_db)) -> dict:
    def count(model, *where) -> int:  # noqa: ANN001
        return int(db.scalar(select(func.count()).select_from(model).where(*where)) or 0)

    rows = db.execute(select(UsageRecord.provider, UsageRecord.operation, UsageRecord.is_simulated,
                             UsageRecord.success, func.count(), func.coalesce(func.sum(UsageRecord.cost_cents), 0),
                             func.avg(UsageRecord.latency_ms))
                      .group_by(UsageRecord.provider, UsageRecord.operation, UsageRecord.is_simulated,
                                UsageRecord.success)).all()
    storage_bytes = int(db.scalar(select(func.coalesce(func.sum(GeneratedAsset.size_bytes), 0))) or 0) + \
        int(db.scalar(select(func.coalesce(func.sum(Book.file_size), 0))) or 0)
    return {
        "users": count(Profile), "books": count(Book), "movies": count(Movie),
        "movies_completed": count(Movie, Movie.status == "completed"),
        "active_jobs": count(GenerationJob, GenerationJob.status.in_(queue.ACTIVE)),
        "failed_jobs": count(GenerationJob, GenerationJob.status == queue.FAILED),
        "renders_verified": count(MovieRender, MovieRender.status == "verified"),
        "estimated_cost_cents": int(db.scalar(select(func.coalesce(func.sum(UsageRecord.cost_cents), 0))
                                              .where(UsageRecord.is_simulated.is_(False))) or 0),
        "storage_bytes": storage_bytes,
        "open_copyright_reports": count(CopyrightReport, CopyrightReport.status.in_(("open", "reviewing"))),
        "usage": _usage_rows(rows),
        "real_call_success": _real_call_success(rows),
        "movies_by_kind": _movies_by_kind(db),
        "provider_performance": _provider_performance(db),
        "providers": get_providers().status(),
    }


# Claude returns the tokens it billed, so its cost is the reported usage × list price. Replicate and
# ElevenLabs return no price per request: their costs are list price × units and labelled as estimates.
COST_SOURCE = {"anthropic": "reported", "demo": "none"}


def _usage_rows(rows) -> list[dict]:  # noqa: ANN001
    agg: dict[tuple, dict] = {}
    for p, o, sim, ok, n, c, lat in rows:
        d = agg.setdefault((p, o), {"provider": p, "operation": o, "calls": 0, "real_calls": 0, "demo_calls": 0,
                                    "failed_calls": 0, "cost_cents": 0, "avg_latency_ms": 0,
                                    "cost_source": COST_SOURCE.get(p, "estimated"), "_lat": []})
        d["calls"] += int(n)
        if not ok:
            d["failed_calls"] += int(n)
        elif sim:
            d["demo_calls"] += int(n)
        else:
            d["real_calls"] += int(n)
            d["cost_cents"] += int(c)
        if lat is not None and ok:
            d["_lat"].append((float(lat), int(n)))
    out = []
    for d in agg.values():
        w = sum(n for _, n in d["_lat"])
        d["avg_latency_ms"] = int(sum(lat * n for lat, n in d["_lat"]) / w) if w else 0
        del d["_lat"]
        out.append(d)
    return sorted(out, key=lambda d: (d["provider"], d["operation"]))


def _real_call_success(rows) -> list[dict]:  # noqa: ANN001
    """Per real provider: calls that succeeded vs failed. A rate is only given when real calls exist."""
    agg: dict[str, dict] = {}
    for p, _o, sim, ok, n, _c, _lat in rows:
        if sim or p in ("demo", "unknown"):
            continue
        d = agg.setdefault(p, {"provider": p, "succeeded": 0, "failed": 0})
        d["succeeded" if ok else "failed"] += int(n)
    for d in agg.values():
        total = d["succeeded"] + d["failed"]
        d["success_rate"] = round(100 * d["succeeded"] / total, 1) if total else None
    return sorted(agg.values(), key=lambda d: d["provider"])


def _movies_by_kind(db: Session) -> dict:
    out: dict[str, int] = {}
    for m in db.scalars(select(Movie).where(Movie.status.in_(("completed", "failed")))).all():
        k = production_kind(db, m)["kind"]
        out[k] = out.get(k, 0) + 1
    return out


def _provider_performance(db: Session) -> list[dict]:
    rows = db.execute(select(GenerationJob.job_type, GenerationJob.status, func.count())
                      .group_by(GenerationJob.job_type, GenerationJob.status)).all()
    agg: dict[str, dict] = {}
    for jt, st, n in rows:
        d = agg.setdefault(jt, {"job_type": jt, "total": 0, "failed": 0, "completed": 0})
        d["total"] += n
        if st == queue.FAILED:
            d["failed"] += n
        if st == queue.COMPLETED:
            d["completed"] += n
    for d in agg.values():
        d["success_rate"] = round(100 * d["completed"] / max(1, d["completed"] + d["failed"]), 1)
    return sorted(agg.values(), key=lambda d: d["job_type"])


@router.get("/admin/jobs")
def admin_jobs(status: str | None = Query(None, pattern="^(PENDING|PROCESSING|COMPLETED|FAILED|CANCELLED)$"),
               movie_id: uuid.UUID | None = None, limit: int = Query(100, le=500),
               _: Profile = Depends(admin_user), db: Session = Depends(get_db)) -> list[dict]:
    q = select(GenerationJob).order_by(GenerationJob.created_at.desc()).limit(limit)
    if status:
        q = q.where(GenerationJob.status == status)
    if movie_id:
        q = q.where(GenerationJob.movie_id == movie_id)
    out = []
    for j in db.scalars(q).all():
        owner = db.get(Profile, j.user_id)
        out.append({**ser.job(j), "user_email": owner.email if owner else None, "payload": j.payload})
    return out


@router.get("/admin/users")
def admin_users(_: Profile = Depends(admin_user), db: Session = Depends(get_db)) -> list[dict]:
    users = db.scalars(select(Profile).order_by(Profile.created_at.desc()).limit(500)).all()
    out = []
    for u in users:
        out.append({**ser.profile(u), "is_disabled": u.is_disabled,
                    "books": db.scalar(select(func.count()).select_from(Book).where(Book.user_id == u.id)),
                    "movies": db.scalar(select(func.count()).select_from(Movie).where(Movie.user_id == u.id)),
                    "spend_cents": int(db.scalar(select(func.coalesce(func.sum(UsageRecord.cost_cents), 0))
                                                 .where(UsageRecord.user_id == u.id)) or 0)})
    return out


class CreditGrant(BaseModel):
    amount: int = Field(ge=1, le=1_000_000)
    reason: str = Field(min_length=3, max_length=200)


@router.post("/admin/users/{user_id}/credits")
def grant_credits(user_id: uuid.UUID, body: CreditGrant, admin: Profile = Depends(admin_user),
                  db: Session = Depends(get_db)) -> dict:
    u = db.get(Profile, user_id)
    if u is None:
        raise HTTPException(404, "User not found.")
    ledger.grant(db, u.id, body.amount, f"admin-grant:{admin.id}:{time.time_ns()}", body.reason)
    db.commit()
    db.refresh(u)
    return ser.profile(u)


class DisableIn(BaseModel):
    disabled: bool


@router.post("/admin/users/{user_id}/disable")
def disable_user(user_id: uuid.UUID, body: DisableIn, admin: Profile = Depends(admin_user),
                 db: Session = Depends(get_db)) -> dict:
    u = db.get(Profile, user_id)
    if u is None or u.id == admin.id:
        raise HTTPException(400, "Cannot change this account.")
    u.is_disabled = body.disabled
    db.commit()
    return ser.profile(u)


@router.get("/admin/copyright-reports")
def list_reports(_: Profile = Depends(admin_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(CopyrightReport).order_by(CopyrightReport.created_at.desc())).all()
    return [{"id": str(r.id), "reporter_name": r.reporter_name, "reporter_email": r.reporter_email,
             "work_title": r.work_title, "content_reference": r.content_reference, "description": r.description,
             "status": r.status, "resolution_notes": r.resolution_notes, "created_at": r.created_at.isoformat()}
            for r in rows]


class ReportPatch(BaseModel):
    status: str = Field(pattern="^(open|reviewing|actioned|rejected)$")
    resolution_notes: str | None = Field(default=None, max_length=2000)
    disable_book_id: uuid.UUID | None = None


@router.patch("/admin/copyright-reports/{report_id}")
def update_report(report_id: uuid.UUID, body: ReportPatch, _: Profile = Depends(admin_user),
                  db: Session = Depends(get_db)) -> dict:
    r = db.get(CopyrightReport, report_id)
    if r is None:
        raise HTTPException(404, "Report not found.")
    r.status, r.resolution_notes = body.status, body.resolution_notes
    if body.disable_book_id:  # takedown: disable the book and pull every movie made from it
        book = db.get(Book, body.disable_book_id)
        if book is None:
            raise HTTPException(404, "Book not found.")
        book.status = "disabled"
        book.error_message = "Disabled following a copyright report."
        for m in db.scalars(select(Movie).where(Movie.book_id == book.id)).all():
            queue.cancel_movie_jobs(db, m.id)
            m.status, m.error_message = "cancelled", "Removed following a copyright report."
            for rr in db.scalars(select(MovieRender).where(MovieRender.movie_id == m.id)).all():
                rr.status = "failed"
                rr.error_message = "Removed following a copyright report."
    db.commit()
    return {"id": str(r.id), "status": r.status}
