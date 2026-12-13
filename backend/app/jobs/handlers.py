"""Pipeline stage handlers. Each handler is idempotent: re-running it after a crash or a retry
reuses the assets it already produced (looked up by idempotency key) instead of paying twice."""
from __future__ import annotations

import json
import logging
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import log
from app.db.models import (Book, BookChapter, Character, CharacterReference, GeneratedAsset, GenerationJob, Movie,
                           MovieRender, Scene, Screenplay, Storyboard, StoryAnalysis, UsageRecord)
from app.jobs import queue
from app.db.session import SessionLocal
from app.providers.base import PermanentProviderError, TransientProviderError
from app.providers.media import prediction_store
from app.providers.registry import Providers, get_providers
from app.schemas.story import ChapterAnalysis, SceneScript, ScenePlanItem, StoryAnalysisData
from app.services import costs, ffmpeg, ledger
from app.services.assembly import SceneInput, VoiceLine, assemble, poster_from_art
from app.services.chapters import detect_chapters
from app.services.continuity import check_scene
from app.services.extraction import ExtractionError, extract_book
from app.services.intelligence import STYLE_LABELS, HeuristicIntelligence, get_intelligence
from app.storage import Storage, get_storage

logger = logging.getLogger("b2c.pipeline")
DEMO_DIR = Path(__file__).resolve().parents[1] / "demo_assets"


class Defer(Exception):  # noqa: N818
    def __init__(self, seconds: float, message: str) -> None:
        super().__init__(message)
        self.seconds, self.message = seconds, message


class JobFailed(PermanentProviderError):
    pass


@dataclass
class Ctx:
    db: Session
    job: GenerationJob
    providers: Providers
    storage: Storage
    work: Path

    def progress(self, pct: float, message: str | None = None) -> None:
        queue.progress(self.db, self.job, int(pct), message)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def curated() -> dict:
    return json.loads((DEMO_DIR / "elves_curated.json").read_text())


def bible(db: Session, book_id: uuid.UUID) -> list[dict]:
    chars = db.scalars(select(Character).where(Character.book_id == book_id).order_by(Character.sort_order)).all()
    keys = ("name", "importance", "story_role", "physical_appearance", "age_appearance", "facial_features",
            "hairstyle", "clothing", "body_type", "personality", "voice_characteristics")
    return [{k: getattr(c, k) for k in keys} for c in chars]


# =========================================================================== book
def h_extract_book(ctx: Ctx) -> dict:
    db, job = ctx.db, ctx.job
    book = db.get(Book, job.book_id)
    if book is None:
        raise JobFailed("book not found")
    book.status = "extracting"
    ctx.progress(10, "Reading the file")
    data = ctx.storage.get_bytes(book.storage_path)
    try:
        extracted = extract_book(f"book.{book.file_format}", data)
    except ExtractionError as e:
        book.status, book.error_message = "failed", str(e)
        db.commit()
        raise JobFailed(str(e)) from e
    ctx.progress(55, "Detecting chapters")
    chapters = detect_chapters(extracted)
    db.execute(delete(BookChapter).where(BookChapter.book_id == book.id))
    for ch in chapters:
        db.add(BookChapter(book_id=book.id, user_id=book.user_id, chapter_index=ch.index, title=ch.title,
                           content=ch.content, word_count=ch.word_count))
    from_filename = book.original_filename.rsplit(".", 1)[0]
    if extracted.title and book.title in (from_filename, from_filename.replace("_", " ")):
        old_title = book.title
        book.title = extracted.title[:200]
        for m in db.scalars(select(Movie).where(Movie.book_id == book.id, Movie.title == old_title[:120])).all():
            m.title = extracted.title[:120]  # the user has not renamed it yet: use the book's real title
    book.author = book.author or (extracted.author or None)
    book.word_count, book.status, book.error_message = extracted.word_count, "extracted", None
    db.commit()
    n = (db.scalar(select(func.max(StoryAnalysis.version)).where(StoryAnalysis.book_id == book.id)) or 0) + 1
    queue.enqueue(db, user_id=book.user_id, job_type="analyze_story", stage="story_analysis",
                  idempotency_key=f"analyze:{book.id}:v{n}", book_id=book.id, payload=job.payload)
    return {"chapters": len(chapters), "words": extracted.word_count, "format": extracted.file_format,
            "warnings": extracted.warnings}


def h_analyze_story(ctx: Ctx) -> dict:
    db, job = ctx.db, ctx.job
    book = db.get(Book, job.book_id)
    if book is None:
        raise JobFailed("book not found")
    book.status = "analyzing"
    db.commit()
    chapters = db.scalars(select(BookChapter).where(BookChapter.book_id == book.id)
                          .order_by(BookChapter.chapter_index)).all()
    if not chapters:
        raise JobFailed("no extracted text; extraction must run first")
    use_curated = bool(job.payload.get("curated"))
    intel = HeuristicIntelligence() if use_curated else get_intelligence()
    analyses: list[ChapterAnalysis] = []
    prior: list[str] = []
    for i, ch in enumerate(chapters):
        ctx.progress(5 + 70 * i / len(chapters), f"Reading chapter {i + 1} of {len(chapters)}: {ch.title}")
        r = intel.analyze_chapter(ch.title, ch.content, " ".join(prior[-4:]))
        ledger.record_usage(db, user_id=book.user_id, usage=r.usage, job_id=job.id,
                            idempotency_key=f"usage:{job.id}:ch{ch.chapter_index}")
        analyses.append(r.value)
        ch.summary = r.value.summary
        prior.append(f"[{ch.title}] {r.value.summary}")
        db.commit()
    ctx.progress(80, "Building the global story memory and character bible")
    if use_curated:
        data = StoryAnalysisData.model_validate(curated()["analysis"])
        provider, simulated = "Curated sample (pre-written for the demo story)", True
    else:
        r = intel.synthesize(book.title, book.author, [(c.chapter_index, c.title, c.content) for c in chapters],
                             analyses)
        ledger.record_usage(db, user_id=book.user_id, usage=r.usage, job_id=job.id,
                            idempotency_key=f"usage:{job.id}:synth")
        data, provider, simulated = r.value, intel.label, not intel.is_ai
    version = (db.scalar(select(func.max(StoryAnalysis.version)).where(StoryAnalysis.book_id == book.id)) or 0) + 1
    analysis = StoryAnalysis(book_id=book.id, user_id=book.user_id, version=version, status="completed",
                             provider=provider, is_simulated=simulated, data=data.model_dump())
    db.add(analysis)
    db.flush()
    db.execute(delete(Character).where(Character.book_id == book.id))
    for i, cp in enumerate(data.characters):
        voice = ctx.providers.voice.pick_voice(cp.name, f"{cp.voice_characteristics} {cp.physical_appearance} "
                                                        f"{cp.story_role}")
        db.add(Character(book_id=book.id, analysis_id=analysis.id, user_id=book.user_id, name=cp.name,
                         importance=cp.importance, story_role=cp.story_role,
                         physical_appearance=cp.physical_appearance, age_appearance=cp.age_appearance,
                         facial_features=cp.facial_features, hairstyle=cp.hairstyle, clothing=cp.clothing,
                         body_type=cp.body_type, personality=cp.personality,
                         voice_characteristics=cp.voice_characteristics, voice_id=voice,
                         relationships=[r.model_dump() for r in data.relationships
                                        if cp.name in (r.character_a, r.character_b)],
                         sort_order=i))
    book.status = "analyzed"
    if data.author and data.author != "Unknown" and not book.author:
        book.author = data.author
    for m in db.scalars(select(Movie).where(Movie.book_id == book.id)).all():
        m.analysis_id = analysis.id
    db.commit()
    return {"analysis_id": str(analysis.id), "characters": len(data.characters), "provider": provider}


# =========================================================================== characters
def character_prompt(c: Character, style: str) -> str:
    return (f"Character reference sheet portrait of {c.name}: {c.physical_appearance}. Age: {c.age_appearance}. "
            f"Face: {c.facial_features}. Hair: {c.hairstyle}. Wearing {c.clothing}. Build: {c.body_type}. "
            f"Expression reflecting: {c.personality}. Neutral background, three-quarter view, full head and "
            f"shoulders, consistent design for a film. Style: {STYLE_LABELS.get(style, style)}")


def h_generate_character_image(ctx: Ctx) -> dict:
    db, job = ctx.db, ctx.job
    char = db.get(Character, uuid.UUID(job.payload["character_id"]))
    if char is None:
        raise JobFailed("character not found")
    style = job.payload.get("style", "cinematic_live_action")
    prompt = character_prompt(char, style)
    key = f"charimg:{job.id}"
    asset = ledger.find_asset(db, key)
    if asset is None:
        ctx.progress(20, f"Designing {char.name}")
        res = ctx.providers.image.generate(prompt=prompt, out=ctx.work / "char.png", aspect_ratio="1:1",
                                           reference_images=[], operation="character_image", title=char.name,
                                           subtitle=char.name)
        verify_media(res.path, "image", res.provider or res.usage.provider)
        asset = ledger.save_asset(db, user_id=char.user_id, result=res, asset_type="character_image", key=key,
                                  storage_key=f"{char.user_id}/characters/{char.id}/{job.id}", character_id=char.id,
                                  job_id=job.id, prompt=prompt, metadata={"style": style})
    for ref in db.scalars(select(CharacterReference).where(CharacterReference.character_id == char.id)).all():
        ref.is_primary = False
    ref = CharacterReference(character_id=char.id, user_id=char.user_id, asset_id=asset.id, prompt=prompt,
                             is_primary=True)
    db.add(ref)
    char.approved = False  # a new look must be re-approved
    db.commit()
    return {"reference_id": str(ref.id), "asset_id": str(asset.id), "simulated": asset.is_simulated}


# =========================================================================== screenplay
def _source_for(chapters: list[BookChapter], idxs: list[int], scene_no: int, n_scenes: int, max_words: int = 6000
                ) -> str:
    chosen = [c for c in chapters if c.chapter_index in set(idxs)]
    if not chosen:  # fall back to the proportional slice of the book
        pos = int(len(chapters) * (scene_no - 1) / max(1, n_scenes))
        chosen = chapters[pos:pos + 1] or chapters[-1:]
    text = "\n\n".join(c.content for c in chosen)
    words = text.split()
    return " ".join(words[:max_words])


def h_generate_screenplay(ctx: Ctx) -> dict:
    db, job = ctx.db, ctx.job
    s = get_settings()
    movie = db.get(Movie, job.movie_id)
    if movie is None:
        raise JobFailed("movie not found")
    analysis = db.get(StoryAnalysis, movie.analysis_id) if movie.analysis_id else None
    if analysis is None or analysis.status != "approved":
        raise JobFailed("the story analysis must be approved first")
    settings = movie.settings or {}
    data = StoryAnalysisData.model_validate(analysis.data)
    chapters = db.scalars(select(BookChapter).where(BookChapter.book_id == movie.book_id)
                          .order_by(BookChapter.chapter_index)).all()
    bib = bible(db, movie.book_id)
    creative = settings.get("adaptation_mode") == "cinematic"
    intel = get_intelligence()
    scenes: list[dict] = []
    if job.payload.get("curated"):
        cur = curated()["screenplay"]
        meta = {"logline": cur["logline"], "adaptation_notes": cur["adaptation_notes"]}
        provider, simulated = "Curated sample (pre-written for the demo story)", True
        for raw in cur["scenes"]:
            sc = SceneScript.model_validate({k: v for k, v in raw.items() if k not in ("scene_number",
                                                                                       "source_chapters")})
            scenes.append({**sc.model_dump(), "scene_number": raw["scene_number"],
                           "source_chapters": raw["source_chapters"]})
    else:
        runtime = float(settings.get("target_runtime_sec", 240))
        n_min = max(s.min_scenes, int(runtime // 45))
        n_max = min(s.max_scenes, max(n_min, int(runtime // 15)))
        ctx.progress(5, "Planning scenes from the story memory")
        cts = [(c.chapter_index, c.title, c.content) for c in chapters]
        r = intel.plan_scenes(data, settings, cts, n_min, n_max)
        ledger.record_usage(db, user_id=movie.user_id, usage=r.usage, movie_id=movie.id, job_id=job.id,
                            idempotency_key=f"usage:{job.id}:plan")
        plan_items: list[ScenePlanItem] = r.value.scenes[: s.max_scenes]
        meta = {"logline": r.value.logline, "adaptation_notes": r.value.adaptation_notes}
        provider, simulated = intel.label, not intel.is_ai
        previous = ""
        for k, item in enumerate(plan_items):
            ctx.progress(10 + 80 * k / max(1, len(plan_items)), f"Writing scene {k + 1} of {len(plan_items)}")
            src = _source_for(chapters, item.source_chapters, k + 1, len(plan_items))
            w = intel.write_scene(item, data, bib, src, previous, settings)
            ledger.record_usage(db, user_id=movie.user_id, usage=w.usage, movie_id=movie.id, job_id=job.id,
                                idempotency_key=f"usage:{job.id}:scene{k}")
            sc = w.value
            scenes.append({**sc.model_dump(), "scene_number": k + 1, "source_chapters": item.source_chapters})
            previous = f"Scene {k + 1} '{sc.title}': {sc.description}"
            db.commit()
    # continuity: deterministic checks always; model review when an LLM is configured
    known_locs = [loc.name for loc in data.locations] + [data.setting]
    names = [c["name"] for c in bib]
    for k, sc in enumerate(scenes):
        issues = check_scene(sc, names, known_locs, scenes[k - 1] if k else None, creative)
        if intel.is_ai and not job.payload.get("curated"):
            src = _source_for(chapters, sc["source_chapters"], k + 1, len(scenes))
            rv = intel.review(sc, src, bib, settings)
            ledger.record_usage(db, user_id=movie.user_id, usage=rv.usage, movie_id=movie.id, job_id=job.id,
                                idempotency_key=f"usage:{job.id}:review{k}")
            issues += rv.value.issues
        sc["continuity"] = {"status": "warning" if issues else "ok", "issues": issues,
                            "checked_by": "rules+model" if intel.is_ai else "rules"}
    ctx.progress(95, "Saving screenplay")
    for old in db.scalars(select(Screenplay).where(Screenplay.movie_id == movie.id)).all():
        old.status = "superseded"
    version = (db.scalar(select(func.max(Screenplay.version)).where(Screenplay.movie_id == movie.id)) or 0) + 1
    sp = Screenplay(movie_id=movie.id, user_id=movie.user_id, version=version, status="generated", provider=provider,
                    is_simulated=simulated, data={**meta, "settings_snapshot": settings})
    db.add(sp)
    db.flush()
    for sc in scenes:
        db.add(Scene(movie_id=movie.id, screenplay_id=sp.id, user_id=movie.user_id, scene_number=sc["scene_number"],
                     title=sc["title"][:200], location=sc["location"][:200], time_of_day=sc["time_of_day"][:60],
                     characters=sc["characters"], description=sc["description"],
                     camera_direction=sc["camera_direction"], visual_description=sc["visual_description"],
                     dialogue=sc["dialogue"], narration=sc["narration"], audio_instructions=sc["audio_instructions"],
                     duration_sec=round(float(sc["duration_sec"]), 2), source_chapters=sc["source_chapters"],
                     continuity=sc["continuity"]))
    movie.status = "screenplay"
    db.commit()
    return {"screenplay_id": str(sp.id), "scenes": len(scenes),
            "runtime_sec": round(sum(float(x["duration_sec"]) for x in scenes))}


# =========================================================================== storyboard
def scene_dict(sc: Scene) -> dict:
    return {"scene_number": sc.scene_number, "title": sc.title, "location": sc.location,
            "time_of_day": sc.time_of_day, "characters": sc.characters, "description": sc.description,
            "camera_direction": sc.camera_direction, "visual_description": sc.visual_description,
            "dialogue": sc.dialogue, "narration": sc.narration, "duration_sec": float(sc.duration_sec)}


def approved_references(ctx: Ctx, book_id: uuid.UUID, names: list[str]) -> tuple[list[tuple[Path, str]], list[str]]:
    """Returns ([(file, name)] of approved references, [names whose look is not approved / has no image])."""
    out, missing = [], []
    chars = ctx.db.scalars(select(Character).where(Character.book_id == book_id, Character.name.in_(names))).all()
    chars = sorted(chars, key=lambda c: names.index(c.name))
    for c in chars:
        ref = None
        if c.approved:
            ref = ctx.db.scalar(select(CharacterReference).where(CharacterReference.character_id == c.id,
                                                                 CharacterReference.is_primary.is_(True),
                                                                 CharacterReference.approved.is_(True)))
        if ref is None:
            missing.append(c.name)
            continue
        dest = ctx.work / "refs" / f"{c.id}{Path(ref.asset.storage_path).suffix}"
        if not dest.exists():
            ctx.storage.download_to(ref.asset.storage_path, dest)
        out.append((dest, c.name))
    return out, missing


def h_generate_storyboard(ctx: Ctx) -> dict:
    db, job = ctx.db, ctx.job
    movie = db.get(Movie, job.movie_id)
    if movie is None:
        raise JobFailed("movie not found")
    sp = db.scalar(select(Screenplay).where(Screenplay.movie_id == movie.id, Screenplay.status == "approved"))
    if sp is None:
        raise JobFailed("the screenplay must be approved before storyboarding")
    q = select(Scene).where(Scene.screenplay_id == sp.id).order_by(Scene.scene_number)
    if job.payload.get("scene_ids"):
        q = q.where(Scene.id.in_([uuid.UUID(x) for x in job.payload["scene_ids"]]))
    scenes = db.scalars(q).all()
    settings = movie.settings or {}
    intel = get_intelligence()
    bib = bible(db, movie.book_id)
    done = 0
    for k, sc in enumerate(scenes):
        ctx.progress(5 + 90 * k / max(1, len(scenes)), f"Storyboarding scene {sc.scene_number}: {sc.title}")
        version = (db.scalar(select(func.max(Storyboard.version)).where(Storyboard.scene_id == sc.id)) or 0) + 1
        key = f"sbimg:{sc.id}:v{version}:{job.id}"
        r = intel.storyboard(scene_dict(sc), bib, settings)
        ledger.record_usage(db, user_id=movie.user_id, usage=r.usage, movie_id=movie.id, job_id=job.id,
                            idempotency_key=f"usage:{job.id}:sb{sc.id}")
        data = r.value
        refs, unapproved = approved_references(ctx, movie.book_id, sc.characters)
        asset = ledger.find_asset(db, key)
        if asset is None:
            res = ctx.providers.image.generate(
                prompt=data.key_frame_prompt, out=ctx.work / f"sb_{sc.scene_number}.png",
                aspect_ratio=settings.get("aspect_ratio", "16:9"), reference_images=[p for p, _ in refs],
                reference_labels=[n for _, n in refs],
                operation="storyboard_image", title=f"Scene {sc.scene_number} — {sc.title}",
                subtitle=", ".join(sc.characters))
            verify_media(res.path, "image", res.provider or res.usage.provider)
            asset = ledger.save_asset(db, user_id=movie.user_id, result=res, asset_type="storyboard_image", key=key,
                                      storage_key=f"{movie.user_id}/movies/{movie.id}/storyboards/{sc.id}_v{version}",
                                      movie_id=movie.id, scene_id=sc.id, job_id=job.id, prompt=data.key_frame_prompt,
                                      metadata={"character_references": [n for _, n in refs],
                                                "references_unapproved": unapproved})
        for old in db.scalars(select(Storyboard).where(Storyboard.scene_id == sc.id)).all():
            old.status = "superseded"
        db.add(Storyboard(scene_id=sc.id, movie_id=movie.id, user_id=movie.user_id, version=version,
                          shots=[s.model_dump() for s in data.shots], lighting=data.lighting,
                          composition=f"{data.composition}. Palette: {data.color_palette}", image_asset_id=asset.id,
                          status="generated"))
        if sc.status == "approved":
            sc.status = "draft"
        db.commit()
        done += 1
    if movie.status in ("screenplay", "storyboard", "ready"):
        movie.status = "storyboard"
    db.commit()
    return {"storyboards": done}


# =========================================================================== production
def current_run(movie: Movie) -> int:
    return int((movie.settings or {}).get("production_run", 0))


def latest_storyboard(db: Session, scene_id: uuid.UUID) -> Storyboard | None:
    return db.scalar(select(Storyboard).where(Storyboard.scene_id == scene_id)
                     .order_by(Storyboard.version.desc()).limit(1))


def production_scenes(db: Session, movie: Movie) -> list[Scene]:
    sp = db.scalar(select(Screenplay).where(Screenplay.movie_id == movie.id, Screenplay.status == "approved"))
    if sp is None:
        return []
    return list(db.scalars(select(Scene).where(Scene.screenplay_id == sp.id).order_by(Scene.scene_number)).all())


def h_produce_movie(ctx: Ctx) -> dict:
    db, job = ctx.db, ctx.job
    movie = db.get(Movie, job.movie_id)
    if movie is None:
        raise JobFailed("movie not found")
    scenes = production_scenes(db, movie)
    if not scenes:
        raise JobFailed("no approved screenplay")
    for sc in scenes:
        sb = latest_storyboard(db, sc.id)
        if sb is None or sb.status != "approved" or sb.image_asset_id is None:
            raise JobFailed(f"scene {sc.scene_number} storyboard is not approved")
    run = current_run(movie)
    for sc in scenes:
        queue.enqueue(db, user_id=movie.user_id, job_type="produce_scene", stage="scene_production",
                      idempotency_key=f"prod:{movie.id}:r{run}:scene:{sc.id}", movie_id=movie.id, scene_id=sc.id,
                      parent_job_id=job.id, payload={"run": run}, commit=False)
    queue.enqueue(db, user_id=movie.user_id, job_type="generate_music", stage="music",
                  idempotency_key=f"prod:{movie.id}:r{run}:music", movie_id=movie.id, parent_job_id=job.id,
                  payload={"run": run}, commit=False)
    queue.enqueue(db, user_id=movie.user_id, job_type="assemble_movie", stage="assembly",
                  idempotency_key=f"prod:{movie.id}:r{run}:assemble", movie_id=movie.id, parent_job_id=job.id,
                  payload={"run": run}, delay_seconds=2, commit=False)
    movie.status = "producing"
    db.commit()
    return {"scenes": len(scenes), "run": run}


def resolve_voice(ctx: Ctx, char: Character | None, speaker: str, narrator_voice: str = "") -> str:
    """The voice for a line: the narrator voice chosen in the movie settings, a character's chosen voice, or one
    picked from the character's description. Voice ids from the other mode (demo vs ElevenLabs) are replaced."""
    v = ctx.providers.voice
    known = {x["id"] for x in _voice_ids(v)}
    if char is None:
        if speaker.lower() == "narrator":
            if narrator_voice and ((v.is_simulated and narrator_voice in known)
                                   or (not v.is_simulated and len(narrator_voice) >= 15)):
                return narrator_voice
            return getattr(v, "narrator", "narrator")
        return v.pick_voice(speaker, "")
    vid = char.voice_id or ""
    if v.is_simulated and vid not in getattr(v, "VOICES", {}):
        vid = v.pick_voice(char.name, f"{char.voice_characteristics} {char.physical_appearance}")
    if not v.is_simulated and len(vid) < 15:  # a demo voice key, not a provider voice ID
        vid = v.pick_voice(char.name, f"{char.voice_characteristics} {char.physical_appearance}")
    return vid


def verify_media(path: Path, kind: str, provider: str = "unknown") -> float:
    """A provider's file must exist, be non-empty and decode as the expected media before it is stored.
    Returns its duration. Raises a retryable error otherwise (a truncated download is usually transient)."""
    try:
        return _verify_media(path, kind)
    except TransientProviderError as e:
        e.provider = provider
        raise


def _verify_media(path: Path, kind: str) -> float:
    if not path.exists() or path.stat().st_size == 0:
        raise TransientProviderError(f"{kind} output file is missing or empty")
    if kind == "image":
        from PIL import Image, UnidentifiedImageError
        try:
            with Image.open(path) as im:
                im.verify()
        except (UnidentifiedImageError, OSError) as e:
            raise TransientProviderError("image output is not a readable image") from e
        return 0.0
    try:
        info = ffmpeg.probe(path)
        dur = ffmpeg.duration(path)
    except ffmpeg.FFmpegError as e:
        raise TransientProviderError(f"{kind} output is not a readable media file") from e
    stream = "video" if kind == "video" else "audio"
    if not ffmpeg.has_stream(info, stream) or dur <= 0:
        raise TransientProviderError(f"{kind} output has no {stream} stream")
    return dur


def verify_scene_assets(ctx: Ctx, keys: list[str]) -> None:
    """Before a scene is marked produced: every expected asset is recorded and present in storage at its
    recorded size."""
    for key in keys:
        a = ledger.find_asset(ctx.db, key)
        if a is None:
            raise JobFailed(f"scene asset missing after generation: {key.split(':')[0]}")
        if a.size_bytes and ctx.storage.size(a.storage_path) != a.size_bytes:
            raise TransientProviderError(f"stored {key.split(':')[0]} does not match the generated file")


def _voice_ids(v) -> list[dict]:  # noqa: ANN001
    try:
        return v.list_voices() if v.is_simulated else []  # real voice ids are validated by the provider itself
    except Exception:  # noqa: BLE001
        return []


def h_produce_scene(ctx: Ctx) -> dict:
    db, job = ctx.db, ctx.job
    sc = db.get(Scene, job.scene_id)
    movie = db.get(Movie, job.movie_id)
    if sc is None or movie is None:
        raise JobFailed("scene not found")
    run = job.payload["run"]
    settings = movie.settings or {}
    sb = latest_storyboard(db, sc.id)
    if sb is None or sb.image_asset_id is None:
        raise JobFailed("missing storyboard frame")
    frame_asset = db.get(GeneratedAsset, sb.image_asset_id)
    assert frame_asset is not None
    frame = ctx.storage.download_to(frame_asset.storage_path, ctx.work / f"frame{Path(frame_asset.storage_path).suffix}")
    sc.status = "producing"
    db.commit()
    base = f"{movie.user_id}/movies/{movie.id}/run{run}/scene_{sc.scene_number:03d}"
    style = STYLE_LABELS.get(settings.get("visual_style", ""), "")
    shots = sb.shots or [{"shot_number": 1, "description": sc.description, "duration_sec": float(sc.duration_sec),
                          "camera_angle": "", "framing": "", "camera_movement": ""}]
    step = 0
    # 1. video: shots grouped into <=10s segments, each conditioned on the approved key frame
    segments = costs.plan_segments([float(x.get("duration_sec") or 4) for x in shots])
    steps = len(segments) + 2 + len(sc.dialogue or [])
    for i, seg in enumerate(segments):
        key = f"clip:{sc.id}:r{run}:seg{i}"
        if ledger.find_asset(db, key) is None:
            ctx.progress(100 * step / steps, f"Scene {sc.scene_number}: generating clip {i + 1}/{len(segments)}")
            parts = [shots[j] for j in seg]
            beats = " Then ".join(f"{p['description']} ({p.get('framing', '')} {p.get('camera_angle', '')}, "
                                  f"{p.get('camera_movement', '')})" for p in parts)
            prompt = (f"{beats}. Scene: {sc.visual_description}. Lighting: {sb.lighting}. Style: {style}. "
                      "Keep every character's appearance identical to the reference frame.")
            res = ctx.providers.video.generate(prompt=prompt, start_image=frame, out=ctx.work / f"seg{i}.mp4",
                                               duration_sec=sum(float(p.get("duration_sec") or 4) for p in parts),
                                               aspect_ratio=settings.get("aspect_ratio", "16:9"),
                                               motion_hint=sc.scene_number + i)
            verify_media(res.path, "video", res.provider or res.usage.provider)
            ledger.save_asset(db, user_id=movie.user_id, result=res, asset_type="video_clip", key=key,
                              storage_key=f"{base}/clip_{i:02d}", movie_id=movie.id, scene_id=sc.id, job_id=job.id,
                              prompt=prompt, metadata={"order": i, "run": run, "shots": seg})
            db.commit()
        step += 1
    # 2. narration + dialogue voices
    lines: list[tuple[str, str]] = []
    if (sc.narration or "").strip() and settings.get("narration", "balanced") != "none":
        lines.append(("Narrator", sc.narration.strip()))
    if settings.get("dialogue", "book") != "none":
        lines += [(d["character"], d["line"]) for d in (sc.dialogue or []) if d.get("line", "").strip()]
    chars = {c.name: c for c in db.scalars(select(Character).where(Character.book_id == movie.book_id)).all()}
    for i, (speaker, text) in enumerate(lines):
        key = f"voice:{sc.id}:r{run}:{i}"
        if ledger.find_asset(db, key) is None:
            ctx.progress(100 * step / steps, f"Scene {sc.scene_number}: recording {speaker}")
            voice = resolve_voice(ctx, chars.get(speaker), speaker, settings.get("narrator_voice", ""))
            res = ctx.providers.voice.synthesize(text=text, voice=voice, out=ctx.work / f"voice{i}.mp3",
                                                 operation="narration" if speaker == "Narrator" else "dialogue")
            verify_media(res.path, "voice", res.provider or res.usage.provider)
            ledger.save_asset(db, user_id=movie.user_id, result=res, asset_type="voice", key=key,
                              storage_key=f"{base}/voice_{i:02d}", movie_id=movie.id, scene_id=sc.id, job_id=job.id,
                              prompt=text, metadata={"order": i, "speaker": speaker, "text": text, "voice": voice,
                                                     "run": run})
            db.commit()
        step += 1
    # 3. scene sound effects / ambience
    key = f"sfx:{sc.id}:r{run}"
    if ledger.find_asset(db, key) is None and (sc.audio_instructions or "").strip():
        ctx.progress(100 * step / steps, f"Scene {sc.scene_number}: sound design")
        res = ctx.providers.sfx.generate(prompt=sc.audio_instructions or "room tone",
                                         seconds=min(30.0, float(sc.duration_sec)), out=ctx.work / "sfx.mp3")
        verify_media(res.path, "sfx", res.provider or res.usage.provider)
        ledger.save_asset(db, user_id=movie.user_id, result=res, asset_type="sfx", key=key,
                          storage_key=f"{base}/sfx", movie_id=movie.id, scene_id=sc.id, job_id=job.id,
                          prompt=sc.audio_instructions, metadata={"run": run})
    expected = [f"clip:{sc.id}:r{run}:seg{i}" for i in range(len(segments))]
    expected += [f"voice:{sc.id}:r{run}:{i}" for i in range(len(lines))]
    if (sc.audio_instructions or "").strip():
        expected.append(f"sfx:{sc.id}:r{run}")
    verify_scene_assets(ctx, expected)
    sc.status = "produced"
    db.commit()
    return {"shots": len(shots), "voice_lines": len(lines), "verified_assets": len(expected)}


def h_generate_music(ctx: Ctx) -> dict:
    db, job = ctx.db, ctx.job
    movie = db.get(Movie, job.movie_id)
    if movie is None:
        raise JobFailed("movie not found")
    run = job.payload["run"]
    key = f"music:{movie.id}:r{run}"
    if ledger.find_asset(db, key) is None:
        analysis = db.get(StoryAnalysis, movie.analysis_id) if movie.analysis_id else None
        a = analysis.data if analysis else {}
        seconds = sum(float(s.duration_sec) for s in production_scenes(db, movie)) + 20
        prompt = (f"Instrumental film score for a {a.get('genre', 'drama')} short film. Tone: {a.get('tone', '')}. "
                  f"Themes: {', '.join(a.get('themes', []))}. Gentle, cinematic, no vocals, leaves room for dialogue.")
        ctx.progress(30, "Composing the score")
        res = ctx.providers.music.compose(prompt=prompt, seconds=seconds, out=ctx.work / "music.mp3")
        verify_media(res.path, "music", res.provider or res.usage.provider)
        ledger.save_asset(db, user_id=movie.user_id, result=res, asset_type="music", key=key,
                          storage_key=f"{movie.user_id}/movies/{movie.id}/run{run}/music", movie_id=movie.id,
                          job_id=job.id, prompt=prompt, metadata={"run": run})
        db.commit()
    return {"music": key}


def _asset(db: Session, key: str) -> GeneratedAsset:
    a = ledger.find_asset(db, key)
    if a is None:
        raise JobFailed(f"required asset missing: {key.split(':')[0]}")
    return a


def analysis_for(db: Session, movie: Movie) -> StoryAnalysis | None:
    return db.get(StoryAnalysis, movie.analysis_id) if movie.analysis_id else None


def generate_poster_art(ctx: Ctx, movie: Movie, run: int, analysis: StoryAnalysis | None) -> Path | None:
    """Title-free key art from the real image model, conditioned on the approved references of the main
    characters. Demo image providers are not used for posters: the frame-grab poster stays."""
    if ctx.providers.image.is_simulated:
        return None
    db = ctx.db
    key = f"poster_art:{movie.id}:r{run}"
    asset = ledger.find_asset(db, key)
    if asset is None:
        settings = movie.settings or {}
        data = analysis.data if analysis else {}
        mains = [c.get("name") for c in data.get("characters", []) if c.get("importance") == "main"][:2]
        refs, _ = approved_references(ctx, movie.book_id, [n for n in mains if n])
        prompt = (f"Theatrical film poster key art, portrait 2:3, no text, no letters, no logos. "
                  f"Film adapted from the book: {data.get('logline') or movie.title}. "
                  f"Setting: {str(data.get('setting') or '')[:200]}. Tone: {data.get('tone') or ''}. "
                  f"Featuring {', '.join(n for _, n in refs) or 'the story’s central image'}, composed for a poster, "
                  f"dramatic lighting, empty space at the bottom for the title. "
                  f"Style: {STYLE_LABELS.get(settings.get('visual_style', ''), '')}")
        ctx.progress(12, "Painting the poster")
        res = ctx.providers.image.generate(prompt=prompt, out=ctx.work / "poster_art.png", aspect_ratio="2:3",
                                           reference_images=[p for p, _ in refs],
                                           reference_labels=[n for _, n in refs], operation="poster_image",
                                           title=movie.title)
        verify_media(res.path, "image", res.provider or res.usage.provider)
        asset = ledger.save_asset(db, user_id=movie.user_id, result=res, asset_type="poster_art", key=key,
                                  storage_key=f"{movie.user_id}/movies/{movie.id}/run{run}/poster_art",
                                  movie_id=movie.id, job_id=ctx.job.id, prompt=prompt,
                                  metadata={"run": run, "character_references": [n for _, n in refs]})
        db.commit()
        return res.path
    return ctx.storage.download_to(asset.storage_path, ctx.work / f"poster_art{Path(asset.storage_path).suffix}")


def h_assemble_movie(ctx: Ctx) -> dict:
    db, job = ctx.db, ctx.job
    s = get_settings()
    movie = db.get(Movie, job.movie_id)
    if movie is None:
        raise JobFailed("movie not found")
    siblings = db.scalars(select(GenerationJob).where(GenerationJob.parent_job_id == job.parent_job_id,
                                                      GenerationJob.id != job.id)).all()
    failed = [j for j in siblings if j.status in (queue.FAILED, queue.CANCELLED)]
    if failed:
        raise JobFailed(f"{len(failed)} production step(s) failed; fix and retry production")
    pending = [j for j in siblings if j.status in queue.ACTIVE]
    if pending:
        done = len(siblings) - len(pending)
        raise Defer(3, f"Waiting for scene production ({done}/{len(siblings)} steps done)")
    run = job.payload["run"]
    movie.status = "rendering"
    db.commit()
    settings = movie.settings or {}
    scenes = production_scenes(db, movie)
    inputs: list[SceneInput] = []
    simulated = False
    ctx.progress(5, "Validating that every clip and audio file exists")
    for sc in scenes:
        sb = latest_storyboard(db, sc.id)
        clips = []
        shot_d = [float(x.get("duration_sec") or 4) for x in ((sb.shots if sb else None) or [{}])]
        for i in range(len(costs.plan_segments(shot_d))):
            a = _asset(db, f"clip:{sc.id}:r{run}:seg{i}")
            simulated |= a.is_simulated
            clips.append(ctx.storage.download_to(a.storage_path, ctx.work / f"s{sc.scene_number}_c{i}"
                                                 f"{Path(a.storage_path).suffix}"))
        voices = []
        vassets = db.scalars(select(GeneratedAsset).where(GeneratedAsset.scene_id == sc.id,
                                                          GeneratedAsset.asset_type == "voice")).all()
        vassets = sorted([a for a in vassets if a.metadata_.get("run") == run], key=lambda a: a.metadata_["order"])
        for a in vassets:
            simulated |= a.is_simulated
            p = ctx.storage.download_to(a.storage_path, ctx.work / f"s{sc.scene_number}_v{a.metadata_['order']}"
                                                                    f"{Path(a.storage_path).suffix}")
            voices.append(VoiceLine(p, a.metadata_["text"], a.metadata_["speaker"], words=a.metadata_.get("words")))
        sfx_a = ledger.find_asset(db, f"sfx:{sc.id}:r{run}")
        sfx = ctx.storage.download_to(sfx_a.storage_path, ctx.work / f"s{sc.scene_number}_sfx"
                                                                    f"{Path(sfx_a.storage_path).suffix}") if sfx_a else None
        inputs.append(SceneInput(sc.scene_number, sc.title, clips, voices, sfx, float(sc.duration_sec)))
    m = ledger.find_asset(db, f"music:{movie.id}:r{run}")
    music = ctx.storage.download_to(m.storage_path, ctx.work / f"music{Path(m.storage_path).suffix}") if m else None
    simulated |= bool(m and m.is_simulated)
    render = MovieRender(movie_id=movie.id, user_id=movie.user_id, job_id=job.id, status="rendering",
                         includes_simulated=simulated)
    db.add(render)
    db.commit()
    poster_art = generate_poster_art(ctx, movie, run, analysis_for(db, movie))
    ctx.progress(15, "Rendering scenes with FFmpeg")
    notes = []
    if simulated:
        notes = ["DEMO PRODUCTION — visuals and audio are simulated placeholders,",
                 "not AI-generated. Connect providers for real generation."]
    book = db.get(Book, movie.book_id)
    analysis = db.get(StoryAnalysis, movie.analysis_id) if movie.analysis_id else None
    author = (analysis.data.get("author") if analysis else None) or (book.author if book else "") or ""
    p = get_providers().status()["stages"]
    credit_lines = [f"Story: {p['story']['provider']}", f"Video: {p['video']['provider']}",
                    f"Voices: {p['voice']['provider']}", "Assembled with FFmpeg by Book2Cinema"]
    try:
        result = assemble(scenes=inputs, music=music, work=ctx.work / "render", title=movie.title,
                          book_title=book.title if book else movie.title, author=author,
                          aspect_ratio=settings.get("aspect_ratio", "16:9"), simulated_notes=notes,
                          burn_subtitles=bool(settings.get("subtitles", "burned") == "burned" and s.burn_subtitles),
                          credits_lines=credit_lines)
    except Exception as e:
        render.status, render.error_message = "failed", str(e)[:1000]
        db.commit()
        raise JobFailed(f"render failed: {e}") from e
    poster_source = "frame from the rendered movie"
    if poster_art is not None:
        poster_from_art(poster_art, result.poster, result.thumbnail, movie.title, book.title if book else movie.title)
        poster_source = "AI key art"
    ctx.progress(90, "Uploading and verifying the final movie")
    base = f"{movie.user_id}/movies/{movie.id}/run{run}/final"
    storage = ctx.storage
    storage.put_file(f"{base}/movie.mp4", result.video, "video/mp4")
    storage.put_file(f"{base}/subtitles.vtt", result.vtt, "text/vtt")
    storage.put_file(f"{base}/subtitles.srt", result.srt, "application/x-subrip")
    storage.put_file(f"{base}/poster.jpg", result.poster, "image/jpeg")
    storage.put_file(f"{base}/thumbnail.jpg", result.thumbnail, "image/jpeg")
    if storage.size(f"{base}/movie.mp4") != result.size_bytes:
        raise JobFailed("uploaded movie size does not match the rendered file")
    for typ, name, mime in (("final_video", "movie.mp4", "video/mp4"), ("subtitle", "subtitles.vtt", "text/vtt"),
                            ("poster", "poster.jpg", "image/jpeg"), ("thumbnail", "thumbnail.jpg", "image/jpeg")):
        if not db.scalar(select(GeneratedAsset.id).where(GeneratedAsset.idempotency_key == f"final:{movie.id}:r{run}:{typ}")):
            db.add(GeneratedAsset(user_id=movie.user_id, movie_id=movie.id, job_id=job.id, asset_type=typ,
                                  storage_path=f"{base}/{name}", mime_type=mime,
                                  size_bytes=storage.size(f"{base}/{name}"),
                                  duration_sec=result.duration if typ == "final_video" else None, provider="ffmpeg",
                                  is_simulated=simulated, idempotency_key=f"final:{movie.id}:r{run}:{typ}",
                                  metadata_={"source": poster_source} if typ in ("poster", "thumbnail") else {}))
    render.status, render.verified_at = "verified", utcnow()
    render.video_path, render.subtitle_path = f"{base}/movie.mp4", f"{base}/subtitles.vtt"
    render.poster_path, render.thumbnail_path = f"{base}/poster.jpg", f"{base}/thumbnail.jpg"
    render.duration_sec, render.width, render.height = round(result.duration, 2), result.width, result.height
    render.size_bytes, render.sha256 = result.size_bytes, result.sha256
    render.probe = {"format": {k: result.probe["format"].get(k) for k in ("duration", "size", "bit_rate",
                                                                          "format_name")},
                    "streams": [{k: st.get(k) for k in ("codec_type", "codec_name", "width", "height",
                                                        "sample_rate", "channels")}
                                for st in result.probe.get("streams", [])]}
    settle_movie(db, movie, run)
    movie.status, movie.error_message = "completed", None
    for sc in scenes:
        sc.status = "produced"
    db.commit()
    shutil.rmtree(ctx.work / "render", ignore_errors=True)
    return {"render_id": str(render.id), "duration_sec": round(result.duration, 1), "size_bytes": result.size_bytes,
            "simulated": simulated}


def ledger_sum(db: Session, prefix: str) -> int:
    from app.db.models import CreditTransaction
    return int(db.scalar(select(func.coalesce(func.sum(CreditTransaction.amount), 0))
                         .where(CreditTransaction.idempotency_key.like(f"{prefix}%"))) or 0)


def settle_movie(db: Session, movie: Movie, run: int) -> None:
    """Return the unused part of this run's credit holds. Overruns are absorbed, never charged extra."""
    from app.db.models import CreditTransaction
    actual = int(db.scalar(select(func.coalesce(func.sum(UsageRecord.cost_cents), 0))
                           .where(UsageRecord.movie_id == movie.id)) or 0)
    movie.actual_cost_cents = actual
    already = int((movie.settings or {}).get("pre_run_cost_cents", {}).get(str(run), 0))
    run_cost = max(0, actual - already)
    held = -ledger_sum(db, f"hold:{movie.id}:r{run}:")
    refunded = ledger_sum(db, f"refund:{movie.id}:r{run}:")
    n = db.scalar(select(func.count()).select_from(CreditTransaction)
                  .where(CreditTransaction.idempotency_key.like(f"refund:{movie.id}:r{run}:%"))) or 0
    ledger.refund(db, movie.user_id, movie.id, held - run_cost - refunded, f"refund:{movie.id}:r{run}:{n}",
                  "Unused production estimate returned")


def on_job_failed(db: Session, job: GenerationJob) -> None:
    """Propagate a permanent failure to the book/movie so the user sees it and credits are settled."""
    if job.job_type in ("extract_book", "analyze_story") and job.book_id:
        book = db.get(Book, job.book_id)
        if book and book.status != "failed":
            book.status, book.error_message = "failed", job.error_message
    if job.movie_id and job.job_type in ("produce_movie", "produce_scene", "generate_music", "assemble_movie"):
        movie = db.get(Movie, job.movie_id)
        if movie and movie.status in ("producing", "rendering"):
            movie.status, movie.error_message = "failed", job.error_message
            settle_movie(db, movie, current_run(movie))
    db.commit()


HANDLERS: dict[str, Callable[[Ctx], dict]] = {
    "extract_book": h_extract_book,
    "analyze_story": h_analyze_story,
    "generate_character_image": h_generate_character_image,
    "generate_screenplay": h_generate_screenplay,
    "generate_storyboard": h_generate_storyboard,
    "produce_movie": h_produce_movie,
    "produce_scene": h_produce_scene,
    "generate_music": h_generate_music,
    "assemble_movie": h_assemble_movie,
}


class JobPredictionStore:
    """Keeps paid-for Replicate prediction ids on the job row (``result.replicate_predictions``), written in
    its own committed transaction the moment a prediction is created, so it survives a crash or retry."""

    def __init__(self, job_id: uuid.UUID) -> None:
        self.job_id = job_id

    def _load(self, db: Session) -> GenerationJob | None:
        return db.get(GenerationJob, self.job_id)

    def get(self, key: str) -> str | None:
        with SessionLocal() as db:
            j = self._load(db)
            return ((j.result or {}).get("replicate_predictions") or {}).get(key) if j else None

    def set(self, key: str, prediction_id: str) -> None:
        with SessionLocal() as db:
            j = self._load(db)
            if j is None:
                return
            res = dict(j.result or {})
            preds = dict(res.get("replicate_predictions") or {})
            preds[key] = prediction_id
            res["replicate_predictions"] = preds
            j.result = res
            db.commit()


def run_job(db: Session, job: GenerationJob) -> dict:
    s = get_settings()
    work = s.work_dir / str(job.id)
    work.mkdir(parents=True, exist_ok=True)
    ctx = Ctx(db=db, job=job, providers=get_providers(), storage=get_storage(), work=work)
    token = prediction_store.set(JobPredictionStore(job.id))
    try:
        log(logger, logging.INFO, "job started", job_id=str(job.id), job_type=job.job_type, attempt=job.retry_count)
        return HANDLERS[job.job_type](ctx)
    finally:
        prediction_store.reset(token)
        if job.job_type != "assemble_movie" or job.status != queue.PENDING:
            shutil.rmtree(work, ignore_errors=True)
