"""Books, story analysis, characters and the bundled demo project."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import serializers as ser
from app.api.deps import current_user, owned, rate_limit
from app.core.config import get_settings
from app.core.ratelimit import client_ip
from app.db.models import (Book, BookChapter, Character, CharacterReference, GenerationJob, Movie, Profile,
                           StoryAnalysis)
from app.db.session import get_db
from app.jobs import queue
from app.schemas.api import AnalysisPatch, CharacterCreate, CharacterImageIn, CharacterPatch, MovieSettings
from app.schemas.story import StoryAnalysisData
from app.services.extraction import ExtractionError, detect_format, sanitize_filename
from app.storage import get_storage

router = APIRouter(prefix="/api", tags=["books"])
DEMO_STORY = Path(__file__).resolve().parents[1] / "demo_assets" / "elves_and_the_shoemaker.txt"
RIGHTS_TEXT = {
    "public_domain": "This work is in the public domain in my jurisdiction.",
    "original_work": "I am the author and copyright owner of this work.",
    "licensed": "I hold a license that permits me to create this audiovisual adaptation.",
    "other_authorized": "The rights holder has authorized me to create this adaptation.",
}
MIME = {"pdf": "application/pdf", "epub": "application/epub+zip",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "txt": "text/plain"}


def _create_project(db: Session, user: Profile, *, title: str, data: bytes, filename: str, fmt: str, basis: str,
                    request: Request | None, is_demo: bool, author: str | None = None) -> tuple[Book, Movie]:
    book_id = uuid.uuid4()
    key = f"{user.id}/books/{book_id}/source.{fmt}"
    get_storage().put_bytes(key, data, MIME[fmt])
    ip = client_ip(request) if request else "system"
    book = Book(id=book_id, user_id=user.id, title=title[:200], author=author, original_filename=filename,
                file_format=fmt, file_size=len(data), sha256=hashlib.sha256(data).hexdigest(), storage_path=key,
                status="uploaded", is_demo=is_demo,
                rights_declaration={"basis": basis, "statement": RIGHTS_TEXT[basis],
                                    "accepted_at": datetime.now(timezone.utc).isoformat(),
                                    "ip_hash": hashlib.sha256(ip.encode()).hexdigest()[:16],
                                    "acknowledged": "Owning a copy of a book does not grant film adaptation rights."})
    db.add(book)
    db.flush()
    settings = MovieSettings(visual_style="illustrated_storybook" if is_demo else "cinematic_live_action",
                             target_runtime_sec=200 if is_demo else 240).model_dump()
    movie = Movie(user_id=user.id, book_id=book.id, title=title[:120], status="draft",
                  settings={**settings, "production_run": 0}, demo_mode=is_demo)
    db.add(movie)
    db.flush()
    queue.enqueue(db, user_id=user.id, job_type="extract_book", stage="extraction",
                  idempotency_key=f"extract:{book.id}", book_id=book.id, payload={"curated": is_demo}, commit=False)
    db.commit()
    return book, movie


@router.post("/books", status_code=201,
             dependencies=[Depends(rate_limit("upload", get_settings().upload_rate_limit_per_hour, 3600))])
async def upload_book(request: Request, file: UploadFile = File(...), rights_basis: str = Form(...),
                      rights_confirmed: bool = Form(...), title: str | None = Form(None),
                      user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    s = get_settings()
    if not rights_confirmed or rights_basis not in RIGHTS_TEXT:
        raise HTTPException(400, "You must confirm that you hold the rights to adapt this work.")
    limit = s.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {s.max_upload_mb} MB.")
    filename = sanitize_filename(file.filename or "book")
    try:
        fmt = detect_format(filename, data)
    except ExtractionError as e:
        raise HTTPException(415, str(e)) from e
    if fmt == "txt":
        raise HTTPException(415, "Unsupported file type. Upload a PDF, EPUB or DOCX file.")
    clean_title = (title or "").strip() or filename.rsplit(".", 1)[0].replace("_", " ")
    book, movie = _create_project(db, user, title=clean_title, data=data, filename=filename, fmt=fmt,
                                  basis=rights_basis, request=request, is_demo=False)
    return {"book": ser.book(book), "movie": ser.movie(movie)}


@router.post("/demo/project", status_code=201)
def create_demo_project(request: Request, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    """Creates a project from the bundled public-domain story with curated (pre-written) analysis."""
    existing = db.scalar(select(Movie).join(Book).where(Movie.user_id == user.id, Book.is_demo.is_(True)))
    if existing:
        return {"book": ser.book(db.get(Book, existing.book_id)), "movie": ser.movie(existing), "existing": True}
    data = DEMO_STORY.read_bytes()
    book, movie = _create_project(db, user, title="The Elves and the Shoemaker", data=data,
                                  filename="elves_and_the_shoemaker.txt", fmt="txt", basis="public_domain",
                                  request=request, is_demo=True, author="Brothers Grimm (retold by Sara Cone Bryant)")
    return {"book": ser.book(book), "movie": ser.movie(movie), "existing": False}


@router.get("/books")
def list_books(user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    books = db.scalars(select(Book).where(Book.user_id == user.id).order_by(Book.created_at.desc())).all()
    return [ser.book(b) for b in books]


@router.get("/books/{book_id}")
def get_book(book_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    book = owned(db, Book, book_id, user)
    chapters = db.scalars(select(BookChapter).where(BookChapter.book_id == book.id)
                          .order_by(BookChapter.chapter_index)).all()
    jobs = db.scalars(select(GenerationJob).where(GenerationJob.book_id == book.id)
                      .order_by(GenerationJob.created_at)).all()
    return {**ser.book(book),
            "chapters": [{"index": c.chapter_index, "title": c.title, "word_count": c.word_count,
                          "summary": c.summary, "preview": c.content[:400]} for c in chapters],
            "jobs": [ser.job(j) for j in jobs]}


@router.get("/books/{book_id}/chapters/{index}")
def get_chapter(book_id: uuid.UUID, index: int, user: Profile = Depends(current_user),
                db: Session = Depends(get_db)) -> dict:
    book = owned(db, Book, book_id, user)
    ch = db.scalar(select(BookChapter).where(BookChapter.book_id == book.id, BookChapter.chapter_index == index))
    if ch is None:
        raise HTTPException(404, "Chapter not found.")
    return {"index": ch.chapter_index, "title": ch.title, "content": ch.content, "word_count": ch.word_count,
            "summary": ch.summary}


@router.delete("/books/{book_id}", status_code=204)
def delete_book(book_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> None:
    book = owned(db, Book, book_id, user)
    if db.scalar(select(func.count()).select_from(Movie).where(Movie.book_id == book.id,
                                                              Movie.status.in_(("producing", "rendering")))):
        raise HTTPException(409, "A movie from this book is in production. Cancel it first.")
    get_storage().delete_prefix(f"{user.id}/books/{book.id}")
    for m in db.scalars(select(Movie).where(Movie.book_id == book.id)).all():
        get_storage().delete_prefix(f"{user.id}/movies/{m.id}")
    db.delete(book)
    db.commit()


# --------------------------------------------------------------------------- analysis
def _latest_analysis(db: Session, book_id: uuid.UUID) -> StoryAnalysis | None:
    return db.scalar(select(StoryAnalysis).where(StoryAnalysis.book_id == book_id)
                     .order_by(StoryAnalysis.version.desc()).limit(1))


@router.get("/books/{book_id}/analysis")
def get_analysis(book_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    book = owned(db, Book, book_id, user)
    a = _latest_analysis(db, book.id)
    job = db.scalar(select(GenerationJob).where(GenerationJob.book_id == book.id)
                    .order_by(GenerationJob.created_at.desc()).limit(1))
    return {"book": ser.book(book), "analysis": ser.analysis(a) if a else None, "job": ser.job(job) if job else None}


@router.patch("/analyses/{analysis_id}")
def patch_analysis(analysis_id: uuid.UUID, body: AnalysisPatch, user: Profile = Depends(current_user),
                   db: Session = Depends(get_db)) -> dict:
    a = owned(db, StoryAnalysis, analysis_id, user)
    merged = {**a.data, **body.model_dump(exclude_none=True)}
    try:
        data = StoryAnalysisData.model_validate(merged)
    except ValidationError as e:
        raise HTTPException(422, f"Invalid analysis: {e.errors()[0]['msg']}") from e
    a.data = data.model_dump()
    if a.status == "approved":
        a.status, a.approved_at = "completed", None  # edits require re-approval
    db.commit()
    return ser.analysis(a)


@router.post("/analyses/{analysis_id}/approve")
def approve_analysis(analysis_id: uuid.UUID, user: Profile = Depends(current_user),
                     db: Session = Depends(get_db)) -> dict:
    a = owned(db, StoryAnalysis, analysis_id, user)
    if a.status not in ("completed", "approved"):
        raise HTTPException(409, "The analysis is not finished yet.")
    a.status, a.approved_at = "approved", datetime.now(timezone.utc)
    db.commit()
    return ser.analysis(a)


@router.post("/books/{book_id}/reanalyze", status_code=202)
def reanalyze(book_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    book = owned(db, Book, book_id, user)
    if db.scalar(select(GenerationJob.id).where(GenerationJob.book_id == book.id,
                                                GenerationJob.status.in_(queue.ACTIVE))):
        raise HTTPException(409, "Analysis is already running.")
    n = (db.scalar(select(func.max(StoryAnalysis.version)).where(StoryAnalysis.book_id == book.id)) or 0) + 1
    job = queue.enqueue(db, user_id=user.id, job_type="analyze_story", stage="story_analysis",
                        idempotency_key=f"analyze:{book.id}:v{n}", book_id=book.id,
                        payload={"curated": False})
    return ser.job(job)


# --------------------------------------------------------------------------- characters
@router.get("/books/{book_id}/characters")
def list_characters(book_id: uuid.UUID, user: Profile = Depends(current_user), db: Session = Depends(get_db)
                    ) -> dict:
    book = owned(db, Book, book_id, user)
    chars = db.scalars(select(Character).where(Character.book_id == book.id).order_by(Character.sort_order)).all()
    jobs = db.scalars(select(GenerationJob).where(GenerationJob.user_id == user.id,
                                                  GenerationJob.job_type == "generate_character_image",
                                                  GenerationJob.status.in_(queue.ACTIVE))).all()
    return {"characters": [ser.character(db, c) for c in chars],
            "active_jobs": [{**ser.job(j), "character_id": j.payload.get("character_id")}
                            for j in jobs if j.payload.get("book_id") == str(book.id)]}


@router.post("/books/{book_id}/characters", status_code=201)
def add_character(book_id: uuid.UUID, body: CharacterCreate, user: Profile = Depends(current_user),
                  db: Session = Depends(get_db)) -> dict:
    book = owned(db, Book, book_id, user)
    n = db.scalar(select(func.count()).select_from(Character).where(Character.book_id == book.id)) or 0
    if n >= 40:
        raise HTTPException(400, "A book can have at most 40 characters.")
    c = Character(book_id=book.id, user_id=user.id, sort_order=n, **body.model_dump(exclude_none=True))
    db.add(c)
    db.commit()
    return ser.character(db, c)


@router.patch("/characters/{character_id}")
def patch_character(character_id: uuid.UUID, body: CharacterPatch, user: Profile = Depends(current_user),
                    db: Session = Depends(get_db)) -> dict:
    c = owned(db, Character, character_id, user)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    c.approved = False
    db.commit()
    return ser.character(db, c)


@router.delete("/characters/{character_id}", status_code=204)
def delete_character(character_id: uuid.UUID, user: Profile = Depends(current_user),
                     db: Session = Depends(get_db)) -> None:
    c = owned(db, Character, character_id, user)
    db.delete(c)
    db.commit()


@router.post("/characters/{character_id}/approve")
def approve_character(character_id: uuid.UUID, user: Profile = Depends(current_user),
                      db: Session = Depends(get_db)) -> dict:
    c = owned(db, Character, character_id, user)
    c.approved = True
    for r in db.scalars(select(CharacterReference).where(CharacterReference.character_id == c.id)).all():
        r.approved = r.is_primary
    db.commit()
    return ser.character(db, c)


@router.post("/characters/{character_id}/images", status_code=202,
             dependencies=[Depends(rate_limit("charimg", 30, 3600))])
def generate_character_image(character_id: uuid.UUID, body: CharacterImageIn,
                             user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    c = owned(db, Character, character_id, user)
    s = get_settings()
    n = db.scalar(select(func.count()).select_from(CharacterReference)
                  .where(CharacterReference.character_id == c.id)) or 0
    if n >= s.max_regenerations_per_scene * 2:
        raise HTTPException(429, "Image limit reached for this character.")
    if db.scalar(select(GenerationJob.id).where(GenerationJob.job_type == "generate_character_image",
                                                GenerationJob.status.in_(queue.ACTIVE),
                                                GenerationJob.user_id == user.id,
                                                GenerationJob.idempotency_key.like(f"charimg:{c.id}:%"))):
        raise HTTPException(409, "An image for this character is already being generated.")
    style = body.style
    if style is None:
        m = db.scalar(select(Movie).where(Movie.book_id == c.book_id).order_by(Movie.created_at.desc()).limit(1))
        style = (m.settings or {}).get("visual_style", "cinematic_live_action") if m else "cinematic_live_action"
    job = queue.enqueue(db, user_id=user.id, job_type="generate_character_image", stage="character_images",
                        idempotency_key=f"charimg:{c.id}:{n + 1}", book_id=c.book_id,
                        payload={"character_id": str(c.id), "style": style, "book_id": str(c.book_id)})
    return ser.job(job)


@router.post("/characters/{character_id}/references/{ref_id}/primary")
def set_primary_reference(character_id: uuid.UUID, ref_id: uuid.UUID, user: Profile = Depends(current_user),
                          db: Session = Depends(get_db)) -> dict:
    c = owned(db, Character, character_id, user)
    refs = db.scalars(select(CharacterReference).where(CharacterReference.character_id == c.id)).all()
    if ref_id not in {r.id for r in refs}:
        raise HTTPException(404, "Reference not found.")
    for r in refs:
        r.is_primary = r.id == ref_id
    c.approved = False
    db.commit()
    return ser.character(db, c)
