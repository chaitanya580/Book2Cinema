"""Movie projects: customization, screenplay, storyboard, production and theatre."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api import serializers as ser
from app.api.deps import current_user, owned, rate_limit
from app.core.config import get_settings
from app.db.models import (Book, Character, GeneratedAsset, GenerationJob, Movie, MovieRender, Profile, Scene,
                           Screenplay, Storyboard, StoryAnalysis, UsageRecord)
from app.db.session import get_db
from app.jobs import queue
from app.jobs.handlers import current_run, latest_storyboard, production_scenes
from app.providers.registry import get_providers
from app.schemas.api import MoviePatch, ProductionConfirm, ScenePatch, StoryboardPatch
from app.services.production_status import production_kind
from app.services import costs, ledger
from app.services.continuity import check_scene

router = APIRouter(prefix="/api", tags=["movies"])

STATUS_GROUPS = {"processing": ("producing", "rendering"), "completed": ("completed",), "failed": ("failed",)}


def _active_jobs(db: Session, movie: Movie) -> list[GenerationJob]:
    return list(db.scalars(select(GenerationJob).where(
        ((GenerationJob.movie_id == movie.id) | (GenerationJob.book_id == movie.book_id)),
        GenerationJob.status.in_(queue.ACTIVE)).order_by(GenerationJob.created_at)).all())


def _current_screenplay(db: Session, movie_id: uuid.UUID) -> Screenplay | None:
    return db.scalar(select(Screenplay).where(Screenplay.movie_id == movie_id, Screenplay.status != "superseded")
                     .order_by(Screenplay.version.desc()).limit(1))


def _latest_render(db: Session, movie_id: uuid.UUID) -> MovieRender | None:
    return db.scalar(select(MovieRender).where(MovieRender.movie_id == movie_id)
                     .order_by(MovieRender.created_at.desc()).limit(1))


def _thumbnail(db: Session, m: Movie) -> str | None:
    r = db.scalar(select(MovieRender).where(MovieRender.movie_id == m.id, MovieRender.status == "verified")
                  .order_by(MovieRender.created_at.desc()).limit(1))
    if r:
        return ser.url(r.thumbnail_path)
    a = db.scalar(select(GeneratedAsset).where(GeneratedAsset.movie_id == m.id,
                                               GeneratedAsset.asset_type == "storyboard_image")
                  .order_by(GeneratedAsset.created_at).limit(1))
    return ser.url(a.storage_path) if a else None


def project_state(db: Session, m: Movie) -> dict:
    """Everything the project hub needs to show the user's position in the pipeline."""
    book = db.get(Book, m.book_id)
    analysis = db.scalar(select(StoryAnalysis).where(StoryAnalysis.book_id == m.book_id)
                         .order_by(StoryAnalysis.version.desc()).limit(1))
    chars = db.scalars(select(Character).where(Character.book_id == m.book_id)).all()
    sp = _current_screenplay(db, m.id)
    scenes = list(db.scalars(select(Scene).where(Scene.screenplay_id == sp.id)).all()) if sp else []
    sbs = [latest_storyboard(db, s.id) for s in scenes]
    render = _latest_render(db, m.id)
    main_unapproved = [c.name for c in chars if c.importance == "main" and not c.approved]
    steps = {
        "upload": "done" if book and book.status not in ("uploaded", "extracting", "failed") else
                  ("failed" if book and book.status == "failed" else "active"),
        "analysis": "done" if analysis and analysis.status == "approved" else
                    ("review" if analysis else "pending"),
        "characters": "done" if chars and not main_unapproved and all(c.approved for c in chars) else
                      ("review" if chars else "pending"),
        "customize": "done" if m.settings.get("customized") else "pending",
        "screenplay": "done" if sp and sp.status == "approved" else ("review" if sp else "pending"),
        "storyboard": "done" if sbs and all(b and b.status == "approved" for b in sbs) else
                      ("review" if any(sbs) else "pending"),
        "production": {"completed": "done", "failed": "failed", "producing": "active", "rendering": "active"}
        .get(m.status, "pending"),
    }
    return {
        "book": ser.book(book) if book else None,
        "analysis": {"id": str(analysis.id), "status": analysis.status, "is_simulated": analysis.is_simulated,
                     "provider": analysis.provider} if analysis else None,
        "characters": {"total": len(chars), "approved": sum(c.approved for c in chars),
                       "main_unapproved": main_unapproved},
        "screenplay": {"id": str(sp.id), "status": sp.status, "version": sp.version, "scenes": len(scenes),
                       "runtime_sec": round(sum(float(s.duration_sec) for s in scenes))} if sp else None,
        "storyboard": {"total": len(scenes), "generated": sum(1 for b in sbs if b),
                       "approved": sum(1 for b in sbs if b and b.status == "approved")},
        "render": ser.render(render, m.title),
        "steps": steps,
        "active_jobs": [ser.job(j) for j in _active_jobs(db, m)],
        "thumbnail_url": _thumbnail(db, m),
        "production_kind": production_kind(db, m),
    }


@router.get("/movies")
def list_movies(status: str = Query("all", pattern="^(all|processing|completed|failed|draft)$"),
                user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    q = select(Movie).where(Movie.user_id == user.id).order_by(Movie.updated_at.desc())
    if status in STATUS_GROUPS:
        q = q.where(Movie.status.in_(STATUS_GROUPS[status]))
    elif status == "draft":
        q = q.where(Movie.status.in_(("draft", "screenplay", "storyboard", "ready")))
    out = []
    for m in db.scalars(q).all():
        book = db.get(Book, m.book_id)
        active = db.scalar(select(GenerationJob).where(
            ((GenerationJob.movie_id == m.id) | (GenerationJob.book_id == m.book_id)),
            GenerationJob.status.in_(queue.ACTIVE)).order_by(GenerationJob.created_at.desc()).limit(1))
        out.append(ser.movie(m, {"book": {"id": str(book.id), "title": book.title, "status": book.status,
                                          "error_message": book.error_message, "is_demo": book.is_demo}
                                 if book else None,
                                 "active_job": ser.job(active) if active else None,
                                 "production_kind": production_kind(db, m),
                                 "thumbnail_url": _thumbnail(db, m)}))
    return out


@router.get("/movies/{movie_id}")
def get_movie(movie_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    return ser.movie(m, project_state(db, m))


@router.patch("/movies/{movie_id}")
def patch_movie(movie_id: uuid.UUID, body: MoviePatch, user: Profile = Depends(current_user),
                db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    if m.status in ("producing", "rendering"):
        raise HTTPException(409, "Settings cannot change while the movie is in production.")
    if body.title is not None:
        m.title = body.title.strip()
    if body.description is not None:
        m.description = body.description.strip()
    if body.settings is not None:
        old = m.settings or {}
        new = body.settings.model_dump()
        m.settings = {**old, **new, "customized": True}
        changed = {k for k in new if old.get(k) != new[k]}
        if changed & {"visual_style", "aspect_ratio"}:
            # storyboards no longer match the chosen look: require re-approval
            db.execute(update(Storyboard).where(Storyboard.movie_id == m.id, Storyboard.status == "approved")
                       .values(status="generated", approved_at=None))
            if m.status in ("ready",):
                m.status = "storyboard"
    db.commit()
    return ser.movie(m, project_state(db, m))


@router.delete("/movies/{movie_id}", status_code=204)
def delete_movie(movie_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> None:
    from app.storage import get_storage
    m = owned(db, Movie, movie_id, user)
    if m.status in ("producing", "rendering"):
        raise HTTPException(409, "Cancel production before deleting.")
    get_storage().delete_prefix(f"{user.id}/movies/{m.id}")
    db.delete(m)
    db.commit()


# --------------------------------------------------------------------------- screenplay
@router.post("/movies/{movie_id}/screenplay/generate", status_code=202,
             dependencies=[Depends(rate_limit("screenplay", 20, 3600))])
def generate_screenplay(movie_id: uuid.UUID, user: Profile = Depends(current_user),
                        db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    if m.status in ("producing", "rendering"):
        raise HTTPException(409, "The movie is in production.")
    a = db.get(StoryAnalysis, m.analysis_id) if m.analysis_id else None
    if a is None or a.status != "approved":
        raise HTTPException(409, "Approve the story analysis first.")
    pending = db.scalars(select(Character.name).where(Character.book_id == m.book_id, Character.importance == "main",
                                                      Character.approved.is_(False))).all()
    if pending:
        raise HTTPException(409, f"Approve the main characters first: {', '.join(pending)}.")
    if not (m.settings or {}).get("customized"):
        raise HTTPException(409, "Review and save the movie customization first.")
    if db.scalar(select(GenerationJob.id).where(GenerationJob.movie_id == m.id,
                                                GenerationJob.job_type == "generate_screenplay",
                                                GenerationJob.status.in_(queue.ACTIVE))):
        raise HTTPException(409, "A screenplay is already being written.")
    book = db.get(Book, m.book_id)
    n = (db.scalar(select(func.max(Screenplay.version)).where(Screenplay.movie_id == m.id)) or 0) + 1
    use_curated = bool(book and book.is_demo and n == 1 and get_providers().llm is None)
    job = queue.enqueue(db, user_id=user.id, job_type="generate_screenplay", stage="screenplay",
                        idempotency_key=f"screenplay:{m.id}:v{n}", movie_id=m.id, book_id=m.book_id,
                        payload={"curated": use_curated})
    return ser.job(job)


@router.get("/movies/{movie_id}/screenplay")
def get_screenplay(movie_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    sp = _current_screenplay(db, m.id)
    job = db.scalar(select(GenerationJob).where(GenerationJob.movie_id == m.id,
                                                GenerationJob.job_type == "generate_screenplay")
                    .order_by(GenerationJob.created_at.desc()).limit(1))
    if sp is None:
        return {"screenplay": None, "job": ser.job(job) if job else None}
    scenes = db.scalars(select(Scene).where(Scene.screenplay_id == sp.id).order_by(Scene.scene_number)).all()
    return {"screenplay": ser.screenplay(sp, list(scenes)), "job": ser.job(job) if job else None}


def _scene_owned(db: Session, scene_id: uuid.UUID, user: Profile) -> tuple[Scene, Movie]:
    sc = owned(db, Scene, scene_id, user)
    m = db.get(Movie, sc.movie_id)
    assert m is not None
    if m.status in ("producing", "rendering"):
        raise HTTPException(409, "The movie is in production.")
    return sc, m


@router.patch("/scenes/{scene_id}")
def patch_scene(scene_id: uuid.UUID, body: ScenePatch, user: Profile = Depends(current_user),
                db: Session = Depends(get_db)) -> dict:
    sc, m = _scene_owned(db, scene_id, user)
    sp = db.get(Screenplay, sc.screenplay_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(sc, k, v)
    names = list(db.scalars(select(Character.name).where(Character.book_id == m.book_id)).all())
    a = db.get(StoryAnalysis, m.analysis_id) if m.analysis_id else None
    locs = [x["name"] for x in (a.data.get("locations", []) if a else [])] + ([a.data.get("setting", "")] if a else [])
    from app.jobs.handlers import scene_dict
    issues = check_scene(scene_dict(sc), names, locs, None, (m.settings or {}).get("adaptation_mode") == "cinematic")
    sc.continuity = {"status": "warning" if issues else "ok", "issues": issues, "checked_by": "rules",
                     "edited_by_user": True}
    if sp and sp.status == "approved":
        sp.status, sp.approved_at = "generated", None
    db.commit()
    return ser.scene(sc)


@router.post("/movies/{movie_id}/screenplay/approve")
def approve_screenplay(movie_id: uuid.UUID, user: Profile = Depends(current_user),
                       db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    sp = _current_screenplay(db, m.id)
    if sp is None:
        raise HTTPException(409, "There is no screenplay to approve.")
    sp.status, sp.approved_at = "approved", datetime.now(timezone.utc)
    if m.status in ("draft", "screenplay"):
        m.status = "screenplay"
    db.commit()
    scenes = db.scalars(select(Scene).where(Scene.screenplay_id == sp.id).order_by(Scene.scene_number)).all()
    return ser.screenplay(sp, list(scenes))


# --------------------------------------------------------------------------- storyboard
@router.post("/movies/{movie_id}/storyboard/generate", status_code=202,
             dependencies=[Depends(rate_limit("storyboard", 20, 3600))])
def generate_storyboard(movie_id: uuid.UUID, user: Profile = Depends(current_user),
                        db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    sp = _current_screenplay(db, m.id)
    if sp is None or sp.status != "approved":
        raise HTTPException(409, "Approve the screenplay before storyboarding.")
    if db.scalar(select(GenerationJob.id).where(GenerationJob.movie_id == m.id,
                                                GenerationJob.job_type == "generate_storyboard",
                                                GenerationJob.status.in_(queue.ACTIVE))):
        raise HTTPException(409, "The storyboard is already being drawn.")
    n = db.scalar(select(func.count()).select_from(GenerationJob)
                  .where(GenerationJob.movie_id == m.id, GenerationJob.job_type == "generate_storyboard")) or 0
    job = queue.enqueue(db, user_id=user.id, job_type="generate_storyboard", stage="storyboard",
                        idempotency_key=f"storyboard:{m.id}:sp{sp.id}:{n + 1}", movie_id=m.id,
                        payload={"screenplay_id": str(sp.id)})
    return ser.job(job)


@router.get("/movies/{movie_id}/storyboard")
def get_storyboard(movie_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    sp = _current_screenplay(db, m.id)
    jobs = db.scalars(select(GenerationJob).where(GenerationJob.movie_id == m.id,
                                                  GenerationJob.job_type == "generate_storyboard")
                      .order_by(GenerationJob.created_at.desc()).limit(5)).all()
    if sp is None:
        return {"scenes": [], "jobs": [ser.job(j) for j in jobs]}
    scenes = db.scalars(select(Scene).where(Scene.screenplay_id == sp.id).order_by(Scene.scene_number)).all()
    return {"screenplay_status": sp.status,
            "scenes": [{**ser.scene(s), "storyboard": ser.storyboard(db, latest_storyboard(db, s.id))}
                       for s in scenes],
            "jobs": [ser.job(j) for j in jobs]}


@router.post("/scenes/{scene_id}/storyboard/regenerate", status_code=202,
             dependencies=[Depends(rate_limit("sb-regen", 40, 3600))])
def regenerate_scene_storyboard(scene_id: uuid.UUID, user: Profile = Depends(current_user),
                                db: Session = Depends(get_db)) -> dict:
    sc, m = _scene_owned(db, scene_id, user)
    if sc.regeneration_count >= get_settings().max_regenerations_per_scene:
        raise HTTPException(429, "Regeneration limit reached for this scene.")
    sc.regeneration_count += 1
    db.commit()
    job = queue.enqueue(db, user_id=user.id, job_type="generate_storyboard", stage="storyboard",
                        idempotency_key=f"storyboard:{sc.id}:regen{sc.regeneration_count}", movie_id=m.id,
                        scene_id=sc.id, payload={"scene_ids": [str(sc.id)]})
    return ser.job(job)


@router.patch("/storyboards/{storyboard_id}")
def patch_storyboard(storyboard_id: uuid.UUID, body: StoryboardPatch, user: Profile = Depends(current_user),
                     db: Session = Depends(get_db)) -> dict:
    sb = owned(db, Storyboard, storyboard_id, user)
    _scene_owned(db, sb.scene_id, user)
    if body.shots is not None:
        sb.shots = [s.model_dump() for s in body.shots]
    if body.lighting is not None:
        sb.lighting = body.lighting
    if body.composition is not None:
        sb.composition = body.composition
    sb.status, sb.approved_at = "generated", None
    db.commit()
    return ser.storyboard(db, sb) or {}


@router.post("/scenes/{scene_id}/storyboard/approve")
def approve_scene_storyboard(scene_id: uuid.UUID, user: Profile = Depends(current_user),
                             db: Session = Depends(get_db)) -> dict:
    sc, m = _scene_owned(db, scene_id, user)
    sb = latest_storyboard(db, sc.id)
    if sb is None or sb.image_asset_id is None:
        raise HTTPException(409, "This scene has no storyboard yet.")
    sb.status, sb.approved_at = "approved", datetime.now(timezone.utc)
    sc.status = "approved"
    db.flush()
    _maybe_ready(db, m)
    db.commit()
    return {**ser.scene(sc), "storyboard": ser.storyboard(db, sb)}


@router.post("/movies/{movie_id}/storyboard/approve-all")
def approve_all_storyboards(movie_id: uuid.UUID, user: Profile = Depends(current_user),
                            db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    scenes = production_scenes(db, m)
    for sc in scenes:
        sb = latest_storyboard(db, sc.id)
        if sb is None or sb.image_asset_id is None:
            raise HTTPException(409, f"Scene {sc.scene_number} has no storyboard yet.")
        sb.status, sb.approved_at = "approved", sb.approved_at or datetime.now(timezone.utc)
        sc.status = "approved"
    db.flush()
    _maybe_ready(db, m)
    db.commit()
    return {"approved": len(scenes), "status": m.status}


def _maybe_ready(db: Session, m: Movie) -> None:
    scenes = production_scenes(db, m)
    if scenes and all((b := latest_storyboard(db, s.id)) and b.status == "approved" for s in scenes):
        if m.status in ("draft", "screenplay", "storyboard", "failed", "cancelled", "completed"):
            m.status = "ready"


# --------------------------------------------------------------------------- production
def build_estimate(db: Session, m: Movie) -> tuple[costs.ProductionEstimate, list[str]]:
    p = get_providers()
    scenes = production_scenes(db, m)
    items, versions = [], []
    for sc in scenes:
        sb = latest_storyboard(db, sc.id)
        versions.append(f"{sc.id}:{sb.version if sb else 0}:{sb.status if sb else '-'}")
        shots = (sb.shots if sb else None) or [{"duration_sec": float(sc.duration_sec)}]
        durs = [float(s.get("duration_sec") or 4) for s in shots]
        billed = getattr(get_providers().video, "billed_seconds", costs.video_billed_seconds)
        video_secs = sum(billed(sum(durs[i] for i in seg)) for seg in costs.plan_segments(durs))
        chars = len(sc.narration or "") + sum(len(d.get("line", "")) for d in sc.dialogue or [])
        items.append(costs.SceneEstimate(
            str(sc.id), sc.scene_number, sc.title, float(sc.duration_sec), image_cents=0,
            video_cents=costs.video_cost(video_secs, p.video.is_simulated),
            voice_cents=costs.tts_cost(chars, p.voice.is_simulated),
            sfx_cents=costs.sfx_cost(min(22.0, float(sc.duration_sec)), p.sfx.is_simulated)))
    runtime = sum(i.duration_sec for i in items) + 20
    simulated = [k for k, v in p.status()["stages"].items() if v["simulated"] and k != "story"]
    est = costs.ProductionEstimate(items, costs.music_cost(runtime, p.music.is_simulated), 0, simulated)
    return est, versions


@router.get("/movies/{movie_id}/production/estimate")
def production_estimate(movie_id: uuid.UUID, user: Profile = Depends(current_user),
                        db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    scenes = production_scenes(db, m)
    blockers = []
    if not scenes:
        blockers.append("Approve a screenplay.")
    for sc in scenes:
        sb = latest_storyboard(db, sc.id)
        if sb is None or sb.status != "approved":
            blockers.append(f"Approve the storyboard for scene {sc.scene_number}.")
    est, versions = build_estimate(db, m)
    return {"estimate": est.as_dict(), "confirm_token": est.token(str(m.id), versions),
            "balance_cents": user.credits_balance, "blockers": blockers,
            "can_afford": user.credits_balance >= est.total_cents, "providers": get_providers().status()}


@router.post("/movies/{movie_id}/production", status_code=202,
             dependencies=[Depends(rate_limit("produce", 10, 3600))])
def start_production(movie_id: uuid.UUID, body: ProductionConfirm, user: Profile = Depends(current_user),
                     db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    if not body.accept_cost:
        raise HTTPException(400, "You must accept the estimated cost to start production.")
    if m.status in ("producing", "rendering"):
        raise HTTPException(409, "This movie is already in production.")
    scenes = production_scenes(db, m)
    if not scenes or any((b := latest_storyboard(db, s.id)) is None or b.status != "approved" for s in scenes):
        raise HTTPException(409, "Approve the screenplay and every storyboard before production.")
    est, versions = build_estimate(db, m)
    if body.confirm_token != est.token(str(m.id), versions):
        raise HTTPException(409, "The estimate changed since you reviewed it. Please review the new estimate.")
    run = current_run(m) + 1
    already = db.scalar(select(func.coalesce(func.sum(UsageRecord.cost_cents), 0))
                        .where(UsageRecord.movie_id == m.id)) or 0
    try:
        ledger.hold(db, user.id, m.id, est.total_cents, f"hold:{m.id}:r{run}:initial")
    except ledger.InsufficientCredits as e:
        db.rollback()
        raise HTTPException(402, f"This production needs {est.total_cents} credits; you have "
                                 f"{user.credits_balance}.") from e
    s = dict(m.settings or {})
    s["production_run"] = run
    s["pre_run_cost_cents"] = {**s.get("pre_run_cost_cents", {}), str(run): int(already)}
    m.settings = s
    m.estimated_cost_cents = est.total_cents
    m.production_confirmed_at = datetime.now(timezone.utc)
    m.status, m.error_message = "producing", None
    m.demo_mode = bool(est.simulated_stages)
    db.flush()
    job = queue.enqueue(db, user_id=user.id, job_type="produce_movie", stage="production",
                        idempotency_key=f"prod:{m.id}:r{run}:root", movie_id=m.id, payload={"run": run},
                        max_retries=0, commit=False)
    db.commit()
    return {"job": ser.job(job), "run": run, "held_cents": est.total_cents}


@router.get("/movies/{movie_id}/production")
def production_status(movie_id: uuid.UUID, user: Profile = Depends(current_user),
                      db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    run = current_run(m)
    root = db.scalar(select(GenerationJob).where(GenerationJob.idempotency_key == f"prod:{m.id}:r{run}:root"))
    children = list(db.scalars(select(GenerationJob).where(GenerationJob.parent_job_id == root.id)
                               .order_by(GenerationJob.created_at)).all()) if root else []
    scenes = {s.id: s for s in production_scenes(db, m)}
    weights = [(j, 3 if j.job_type == "assemble_movie" else 1) for j in children]
    total_w = sum(w for _, w in weights) or 1
    overall = (sum(j.progress * w for j, w in weights) / total_w) if children else (root.progress if root else 0)
    if m.status == "completed":
        overall = 100
    usage = db.scalars(select(UsageRecord).where(UsageRecord.movie_id == m.id)).all()
    return {
        "movie": ser.movie(m, {"production_kind": production_kind(db, m)}), "run": run, "overall_progress": round(overall),
        "root": ser.job(root) if root else None,
        "jobs": [{**ser.job(j), "scene_number": scenes[j.scene_id].scene_number if j.scene_id in scenes else None,
                  "scene_title": scenes[j.scene_id].title if j.scene_id in scenes else None} for j in children],
        "cost": {"estimated_cents": m.estimated_cost_cents,
                 "actual_cents": sum(u.cost_cents for u in usage),
                 "simulated_calls": sum(1 for u in usage if u.is_simulated)},
        "render": ser.render(_latest_render(db, m.id), m.title),
        "providers": get_providers().status(),
    }


@router.post("/movies/{movie_id}/production/cancel")
def cancel_production(movie_id: uuid.UUID, user: Profile = Depends(current_user),
                      db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    if m.status not in ("producing", "rendering"):
        raise HTTPException(409, "This movie is not in production.")
    n = queue.cancel_movie_jobs(db, m.id)
    m.status, m.error_message = "cancelled", "Production cancelled by user"
    from app.jobs.handlers import settle_movie
    settle_movie(db, m, current_run(m))
    db.commit()
    return {"cancelled_jobs": n, "status": m.status}


@router.post("/movies/{movie_id}/production/retry", status_code=202)
def retry_production(movie_id: uuid.UUID, user: Profile = Depends(current_user),
                     db: Session = Depends(get_db)) -> dict:
    """Retries the failed steps of the current run. Assets that already exist are reused, so nothing
    that succeeded is generated (or billed) twice."""
    m = owned(db, Movie, movie_id, user)
    if m.status not in ("failed", "cancelled"):
        raise HTTPException(409, "Only a failed or cancelled production can be retried.")
    run = current_run(m)
    root = db.scalar(select(GenerationJob).where(GenerationJob.idempotency_key == f"prod:{m.id}:r{run}:root"))
    if root is None:
        raise HTTPException(409, "Nothing to retry; start production instead.")
    from app.jobs.handlers import ledger_sum
    refunded = ledger_sum(db, f"refund:{m.id}:r{run}:")
    if refunded > 0:  # the failure returned unused credits; hold them again for the retry
        try:
            ledger.hold(db, user.id, m.id, refunded, f"hold:{m.id}:r{run}:retry{root.retry_count + 1}")
        except ledger.InsufficientCredits as e:
            db.rollback()
            raise HTTPException(402, "Not enough credits to retry this production.") from e
    jobs = [root] + list(db.scalars(select(GenerationJob).where(GenerationJob.parent_job_id == root.id)).all())
    reset = 0
    for j in jobs:
        if j.status in (queue.FAILED, queue.CANCELLED) or (j is root and j.status != queue.COMPLETED):
            j.status, j.error_message, j.run_after, j.progress = queue.PENDING, None, queue.now(), 0
            j.retry_count, j.completed_at = 0, None
            reset += 1
    root.retry_count += 1
    m.status, m.error_message = "producing", None
    db.commit()
    return {"reset_jobs": reset}


# --------------------------------------------------------------------------- usage
@router.get("/movies/{movie_id}/usage")
def movie_usage(movie_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Everything this project has used: provider calls and cost, generated assets (real vs demo), scenes
    produced, failed generations and the credit ledger."""
    from app.db.models import CreditTransaction
    m = owned(db, Movie, movie_id, user)
    usage = db.scalars(select(UsageRecord).where(UsageRecord.movie_id == m.id)).all()
    by: dict[tuple, dict] = {}
    for u in usage:
        d = by.setdefault((u.provider, u.operation), {"provider": u.provider, "operation": u.operation, "calls": 0,
                                                      "units": 0.0, "unit_type": u.unit_type, "cost_cents": 0,
                                                      "simulated_calls": 0, "failed_calls": 0})
        d["calls"] += 1
        d["units"] = round(d["units"] + float(u.units or 0), 2)
        d["cost_cents"] += u.cost_cents
        d["simulated_calls"] += int(u.is_simulated)
        d["failed_calls"] += int(not u.success)
    assets = db.scalars(select(GeneratedAsset).where(GeneratedAsset.movie_id == m.id)).all()
    by_type: dict[str, dict] = {}
    for a in assets:
        d = by_type.setdefault(a.asset_type, {"asset_type": a.asset_type, "real": 0, "demo": 0})
        d["demo" if a.is_simulated else "real"] += 1
    jobs = db.scalars(select(GenerationJob).where(GenerationJob.movie_id == m.id)
                      .order_by(GenerationJob.created_at.desc())).all()
    failed = [{**ser.job(j)} for j in jobs if j.status == queue.FAILED]
    retried = sum(j.retry_count for j in jobs)
    scenes = production_scenes(db, m)
    tx = db.scalars(select(CreditTransaction).where(CreditTransaction.movie_id == m.id)).all()
    held = -sum(t.amount for t in tx if t.kind == "hold")
    refunded = sum(t.amount for t in tx if t.kind == "refund")
    return {
        "scenes": {"total": len(scenes), "produced": sum(1 for s in scenes if s.status == "produced"),
                   "storyboarded": sum(1 for s in scenes if latest_storyboard(db, s.id) is not None)},
        "api_usage": sorted(by.values(), key=lambda d: (d["provider"], d["operation"])),
        "api_calls": len(usage), "real_api_calls": sum(1 for u in usage if not u.is_simulated),
        "assets": sorted(by_type.values(), key=lambda d: d["asset_type"]),
        "cost": {"estimated_cents": m.estimated_cost_cents, "actual_cents": sum(u.cost_cents for u in usage)},
        "credits": {"held": held, "refunded": refunded, "consumed": max(0, held - refunded),
                    "balance": user.credits_balance},
        "failures": {"failed_jobs": len(failed), "retries": retried, "recent": failed[:10]},
        "active_jobs": sum(1 for j in jobs if j.status in queue.ACTIVE),
    }


# --------------------------------------------------------------------------- theatre
@router.get("/movies/{movie_id}/theatre")
def theatre(movie_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    m = owned(db, Movie, movie_id, user)
    r = db.scalar(select(MovieRender).where(MovieRender.movie_id == m.id, MovieRender.status == "verified")
                  .order_by(MovieRender.created_at.desc()).limit(1))
    if m.status != "completed" or r is None:
        raise HTTPException(409, "This movie has not finished production yet.")
    book = db.get(Book, m.book_id)
    a = db.get(StoryAnalysis, m.analysis_id) if m.analysis_id else None
    sp = _current_screenplay(db, m.id)
    assets = db.scalars(select(GeneratedAsset).where(GeneratedAsset.movie_id == m.id)).all()
    by_type: dict[str, dict] = {}
    for x in assets:
        d = by_type.setdefault(x.asset_type, {"count": 0, "simulated": 0, "providers": set()})
        d["count"] += 1
        d["simulated"] += int(x.is_simulated)
        d["providers"].add(x.provider)
    return {
        "movie": ser.movie(m, {"production_kind": production_kind(db, m)}), "render": ser.render(r, m.title),
        "book": {"title": book.title if book else None, "author": (a.data.get("author") if a else None)
                 or (book.author if book else None)},
        "genre": a.data.get("genre") if a else None, "logline": (sp.data.get("logline") if sp else None)
        or (a.data.get("logline") if a else None),
        "production": {"analysis_provider": a.provider if a else None,
                       "screenplay_provider": sp.provider if sp else None,
                       "assets": {k: {**v, "providers": sorted(v["providers"])} for k, v in by_type.items()},
                       "actual_cost_cents": m.actual_cost_cents, "scenes": len(production_scenes(db, m))},
    }


@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return ser.job(owned(db, GenerationJob, job_id, user))
