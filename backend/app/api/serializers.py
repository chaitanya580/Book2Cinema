"""DB rows → JSON for the API. Signed URLs are minted here, after the router's ownership check."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (Book, Character, CharacterReference, GeneratedAsset, GenerationJob, Movie, MovieRender,
                           Profile, Scene, Screenplay, Storyboard, StoryAnalysis)
from app.storage import get_storage


def _iso(v: Any) -> Any:
    return v.isoformat() if v is not None and hasattr(v, "isoformat") else v


def url(path: str | None, download: str | None = None) -> str | None:
    if not path:
        return None
    try:
        return get_storage().signed_url(path, download_name=download)
    except Exception:  # noqa: BLE001
        return None


def profile(p: Profile) -> dict:
    return {"id": str(p.id), "email": p.email, "display_name": p.display_name, "role": p.role,
            "credits_balance": p.credits_balance, "created_at": _iso(p.created_at)}


def book(b: Book) -> dict:
    return {"id": str(b.id), "title": b.title, "author": b.author, "original_filename": b.original_filename,
            "file_format": b.file_format, "file_size": b.file_size, "status": b.status, "word_count": b.word_count,
            "is_demo": b.is_demo, "error_message": b.error_message, "rights_declaration": b.rights_declaration,
            "created_at": _iso(b.created_at), "updated_at": _iso(b.updated_at)}


def analysis(a: StoryAnalysis) -> dict:
    return {"id": str(a.id), "book_id": str(a.book_id), "version": a.version, "status": a.status,
            "provider": a.provider, "is_simulated": a.is_simulated, "data": a.data,
            "approved_at": _iso(a.approved_at), "created_at": _iso(a.created_at)}


def asset(a: GeneratedAsset | None) -> dict | None:
    if a is None:
        return None
    return {"id": str(a.id), "asset_type": a.asset_type, "url": url(a.storage_path), "mime_type": a.mime_type,
            "provider": a.provider, "model": a.model, "is_simulated": a.is_simulated,
            "duration_sec": float(a.duration_sec) if a.duration_sec is not None else None,
            "created_at": _iso(a.created_at),
            "references": {k: a.metadata_[k] for k in ("character_references", "references_used",
                                                       "references_prompt_only") if k in (a.metadata_ or {})}}


def character(db: Session, c: Character) -> dict:
    refs = db.scalars(select(CharacterReference).where(CharacterReference.character_id == c.id)
                      .order_by(CharacterReference.created_at.desc())).all()
    return {
        "id": str(c.id), "book_id": str(c.book_id), "name": c.name, "importance": c.importance,
        "story_role": c.story_role, "physical_appearance": c.physical_appearance, "age_appearance": c.age_appearance,
        "facial_features": c.facial_features, "hairstyle": c.hairstyle, "clothing": c.clothing,
        "body_type": c.body_type, "personality": c.personality, "voice_characteristics": c.voice_characteristics,
        "voice_id": c.voice_id, "relationships": c.relationships, "approved": c.approved, "sort_order": c.sort_order,
        "references": [{"id": str(r.id), "is_primary": r.is_primary, "prompt": r.prompt, "asset": asset(r.asset),
                        "style": (r.asset.metadata_ or {}).get("style"), "created_at": _iso(r.created_at)}
                       for r in refs],
    }


def job(j: GenerationJob) -> dict:
    return {"id": str(j.id), "job_type": j.job_type, "stage": j.stage, "status": j.status, "progress": j.progress,
            "message": j.message, "error_message": j.error_message, "retry_count": j.retry_count,
            "max_retries": j.max_retries, "book_id": str(j.book_id) if j.book_id else None,
            "movie_id": str(j.movie_id) if j.movie_id else None, "scene_id": str(j.scene_id) if j.scene_id else None,
            "parent_job_id": str(j.parent_job_id) if j.parent_job_id else None, "result": j.result,
            "created_at": _iso(j.created_at), "started_at": _iso(j.started_at), "completed_at": _iso(j.completed_at)}


def scene(s: Scene) -> dict:
    return {"id": str(s.id), "scene_number": s.scene_number, "title": s.title, "location": s.location,
            "time_of_day": s.time_of_day, "characters": s.characters, "description": s.description,
            "camera_direction": s.camera_direction, "visual_description": s.visual_description,
            "dialogue": s.dialogue, "narration": s.narration, "audio_instructions": s.audio_instructions,
            "duration_sec": float(s.duration_sec), "source_chapters": s.source_chapters, "continuity": s.continuity,
            "status": s.status, "regeneration_count": s.regeneration_count}


def screenplay(sp: Screenplay, scenes: list[Scene]) -> dict:
    return {"id": str(sp.id), "version": sp.version, "status": sp.status, "provider": sp.provider,
            "is_simulated": sp.is_simulated, "logline": sp.data.get("logline"),
            "adaptation_notes": sp.data.get("adaptation_notes"), "approved_at": _iso(sp.approved_at),
            "runtime_sec": round(sum(float(s.duration_sec) for s in scenes)), "scenes": [scene(s) for s in scenes]}


def storyboard(db: Session, sb: Storyboard | None) -> dict | None:
    if sb is None:
        return None
    img = db.get(GeneratedAsset, sb.image_asset_id) if sb.image_asset_id else None
    return {"id": str(sb.id), "version": sb.version, "status": sb.status, "shots": sb.shots, "lighting": sb.lighting,
            "composition": sb.composition, "image": asset(img), "approved_at": _iso(sb.approved_at)}


def render(r: MovieRender | None, title: str = "movie") -> dict | None:
    if r is None:
        return None
    safe = "".join(ch for ch in title if ch.isalnum() or ch in " -_").strip().replace(" ", "_") or "movie"
    return {"id": str(r.id), "status": r.status, "duration_sec": float(r.duration_sec or 0), "width": r.width,
            "height": r.height, "size_bytes": r.size_bytes, "sha256": r.sha256,
            "includes_simulated": r.includes_simulated, "verified_at": _iso(r.verified_at),
            "video_url": url(r.video_path) if r.status == "verified" else None,
            "download_url": url(r.video_path, download=f"{safe}.mp4") if r.status == "verified" else None,
            "subtitles_url": url(r.subtitle_path), "poster_url": url(r.poster_path),
            "thumbnail_url": url(r.thumbnail_path), "probe": r.probe, "error_message": r.error_message}


def movie(m: Movie, extra: dict | None = None) -> dict:
    return {"id": str(m.id), "book_id": str(m.book_id), "title": m.title, "description": m.description,
            "status": m.status, "settings": m.settings, "estimated_cost_cents": m.estimated_cost_cents,
            "actual_cost_cents": m.actual_cost_cents, "demo_mode": m.demo_mode, "visibility": m.visibility,
            "error_message": m.error_message, "production_confirmed_at": _iso(m.production_confirmed_at),
            "created_at": _iso(m.created_at), "updated_at": _iso(m.updated_at), **(extra or {})}
