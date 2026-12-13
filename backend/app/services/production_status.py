"""What kind of production a movie really is, derived from recorded facts (never from settings).

* ``ai_completed``        verified render; AI analysis and screenplay; no simulated asset or usage in it
* ``demo_completed``      verified render made entirely from demo placeholders
* ``mixed_completed``     verified render mixing real AI output and demo placeholders
* ``partially_completed`` production stopped (failed) after some scenes were produced
* ``failed``              production failed before any scene was produced
* ``in_progress``         production or rendering running
* ``draft``               not in production yet
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import GeneratedAsset, Movie, MovieRender, Scene, Screenplay, StoryAnalysis, UsageRecord

LABELS = {
    "ai_completed": "AI production completed",
    "demo_completed": "Demo completed",
    "mixed_completed": "Completed (partly AI, partly demo)",
    "partially_completed": "Partially completed",
    "failed": "Failed",
    "in_progress": "In production",
    "draft": "Draft",
}


def production_kind(db: Session, movie: Movie) -> dict:
    produced = int(db.scalar(select(func.count()).select_from(Scene).join(Screenplay)
                             .where(Screenplay.movie_id == movie.id, Screenplay.status == "approved",
                                    Scene.status == "produced")) or 0)
    total = int(db.scalar(select(func.count()).select_from(Scene).join(Screenplay)
                          .where(Screenplay.movie_id == movie.id, Screenplay.status == "approved")) or 0)
    facts: dict = {"scenes_produced": produced, "scenes_total": total}

    if movie.status == "completed":
        render = db.scalar(select(MovieRender).where(MovieRender.movie_id == movie.id,
                                                     MovieRender.status == "verified")
                           .order_by(MovieRender.created_at.desc()).limit(1))
        if render is None:  # completed without a verified render is never presented as finished
            kind = "failed"
        else:
            analysis = db.get(StoryAnalysis, movie.analysis_id) if movie.analysis_id else None
            sp = db.scalar(select(Screenplay).where(Screenplay.movie_id == movie.id,
                                                    Screenplay.status == "approved"))
            sim_assets = int(db.scalar(select(func.count()).select_from(GeneratedAsset).where(
                GeneratedAsset.movie_id == movie.id, GeneratedAsset.is_simulated.is_(True),
                GeneratedAsset.provider != "ffmpeg")) or 0)
            real_assets = int(db.scalar(select(func.count()).select_from(GeneratedAsset).where(
                GeneratedAsset.movie_id == movie.id, GeneratedAsset.is_simulated.is_(False),
                GeneratedAsset.provider != "ffmpeg")) or 0)
            sim_calls = int(db.scalar(select(func.count()).select_from(UsageRecord).where(
                UsageRecord.movie_id == movie.id, UsageRecord.is_simulated.is_(True),
                UsageRecord.success.is_(True))) or 0)
            story_ai = bool(analysis and not analysis.is_simulated and sp and not sp.is_simulated)
            facts.update(story_ai=story_ai, real_assets=real_assets, demo_assets=sim_assets,
                         demo_calls=sim_calls, render_includes_simulated=render.includes_simulated)
            any_demo = sim_assets > 0 or sim_calls > 0 or render.includes_simulated or not story_ai
            any_real = real_assets > 0 or story_ai
            kind = "ai_completed" if not any_demo else ("demo_completed" if not any_real else "mixed_completed")
    elif movie.status == "failed":
        kind = "partially_completed" if produced else "failed"
    elif movie.status in ("producing", "rendering"):
        kind = "in_progress"
    else:
        kind = "draft"
    return {"kind": kind, "label": LABELS[kind], **facts}
