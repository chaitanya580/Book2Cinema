"""SQLAlchemy models. Mirror supabase/migrations exactly (column names, types and constraints).

The models are portable (Postgres + SQLite) so the full pipeline can be tested without
infrastructure. The authoritative DDL for production is the SQL migrations.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (JSON, BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Integer,
                        Numeric, String, Text, UniqueConstraint, Uuid)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow,
                                                 nullable=False)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _owner() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)


class Profile(TimestampMixin, Base):
    __tablename__ = "profiles"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    email: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    display_name: Mapped[str | None] = mapped_column(String)
    role: Mapped[str] = mapped_column(String, default="user", nullable=False)
    credits_balance: Mapped[int] = mapped_column(Integer, default=500, nullable=False)
    is_disabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (CheckConstraint("role in ('user','admin')"), CheckConstraint("credits_balance >= 0"))


class LocalCredential(Base):
    """Only used when AUTH_MODE=local (no Supabase). Not part of the Supabase migrations."""
    __tablename__ = "local_auth_credentials"
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    reset_token_hash: Mapped[str | None] = mapped_column(String)
    reset_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Book(TimestampMixin, Base):
    __tablename__ = "books"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _owner()
    title: Mapped[str] = mapped_column(String, nullable=False)
    author: Mapped[str | None] = mapped_column(String)
    original_filename: Mapped[str] = mapped_column(String, nullable=False)
    file_format: Mapped[str] = mapped_column(String, nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String, nullable=False)
    storage_path: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, default="uploaded", nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rights_declaration: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)

    chapters: Mapped[list[BookChapter]] = relationship(back_populates="book", order_by="BookChapter.chapter_index",
                                                        cascade="all, delete-orphan")


class BookChapter(Base):
    __tablename__ = "book_chapters"
    id: Mapped[uuid.UUID] = _uuid_pk()
    book_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("books.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = _owner()
    chapter_index: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    book: Mapped[Book] = relationship(back_populates="chapters")
    __table_args__ = (UniqueConstraint("book_id", "chapter_index"),)


class StoryAnalysis(TimestampMixin, Base):
    __tablename__ = "story_analyses"
    id: Mapped[uuid.UUID] = _uuid_pk()
    book_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("books.id", ondelete="CASCADE"), nullable=False,
                                               index=True)
    user_id: Mapped[uuid.UUID] = _owner()
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String, default="pending", nullable=False)
    provider: Mapped[str] = mapped_column(String, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("book_id", "version"),)


class Character(TimestampMixin, Base):
    __tablename__ = "characters"
    id: Mapped[uuid.UUID] = _uuid_pk()
    book_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("books.id", ondelete="CASCADE"), nullable=False,
                                               index=True)
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("story_analyses.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID] = _owner()
    name: Mapped[str] = mapped_column(String, nullable=False)
    importance: Mapped[str] = mapped_column(String, default="supporting", nullable=False)
    story_role: Mapped[str | None] = mapped_column(Text)
    physical_appearance: Mapped[str | None] = mapped_column(Text)
    age_appearance: Mapped[str | None] = mapped_column(Text)
    facial_features: Mapped[str | None] = mapped_column(Text)
    hairstyle: Mapped[str | None] = mapped_column(Text)
    clothing: Mapped[str | None] = mapped_column(Text)
    body_type: Mapped[str | None] = mapped_column(Text)
    personality: Mapped[str | None] = mapped_column(Text)
    voice_characteristics: Mapped[str | None] = mapped_column(Text)
    voice_id: Mapped[str | None] = mapped_column(String)
    relationships: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Movie(TimestampMixin, Base):
    __tablename__ = "movies"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _owner()
    book_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("books.id", ondelete="CASCADE"), nullable=False,
                                               index=True)
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("story_analyses.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String, default="draft", nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    estimated_cost_cents: Mapped[int | None] = mapped_column(Integer)
    actual_cost_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    production_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    demo_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    visibility: Mapped[str] = mapped_column(String, default="private", nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    book: Mapped[Book] = relationship()


class Screenplay(TimestampMixin, Base):
    __tablename__ = "screenplays"
    id: Mapped[uuid.UUID] = _uuid_pk()
    movie_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("movies.id", ondelete="CASCADE"), nullable=False,
                                                index=True)
    user_id: Mapped[uuid.UUID] = _owner()
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String, default="generated", nullable=False)
    provider: Mapped[str] = mapped_column(String, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("movie_id", "version"),)


class Scene(TimestampMixin, Base):
    __tablename__ = "scenes"
    id: Mapped[uuid.UUID] = _uuid_pk()
    movie_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("movies.id", ondelete="CASCADE"), nullable=False,
                                                index=True)
    screenplay_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("screenplays.id", ondelete="CASCADE"),
                                                     nullable=False)
    user_id: Mapped[uuid.UUID] = _owner()
    scene_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    location: Mapped[str] = mapped_column(String, nullable=False)
    time_of_day: Mapped[str] = mapped_column(String, nullable=False)
    characters: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    camera_direction: Mapped[str | None] = mapped_column(Text)
    visual_description: Mapped[str | None] = mapped_column(Text)
    dialogue: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    narration: Mapped[str | None] = mapped_column(Text)
    audio_instructions: Mapped[str | None] = mapped_column(Text)
    duration_sec: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=15, nullable=False)
    source_chapters: Mapped[list[int]] = mapped_column(JSONType, default=list, nullable=False)
    continuity: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String, default="draft", nullable=False)
    regeneration_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    __table_args__ = (UniqueConstraint("screenplay_id", "scene_number"),)


class Storyboard(TimestampMixin, Base):
    __tablename__ = "storyboards"
    id: Mapped[uuid.UUID] = _uuid_pk()
    scene_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("scenes.id", ondelete="CASCADE"), nullable=False,
                                                index=True)
    movie_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("movies.id", ondelete="CASCADE"), nullable=False,
                                                index=True)
    user_id: Mapped[uuid.UUID] = _owner()
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    shots: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)
    lighting: Mapped[str | None] = mapped_column(Text)
    composition: Mapped[str | None] = mapped_column(Text)
    image_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("generated_assets.id",
                                                                              ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String, default="generated", nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("scene_id", "version"),)


class GenerationJob(TimestampMixin, Base):
    __tablename__ = "generation_jobs"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _owner()
    book_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("books.id", ondelete="CASCADE"), index=True)
    movie_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("movies.id", ondelete="CASCADE"), index=True)
    scene_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("scenes.id", ondelete="CASCADE"))
    parent_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("generation_jobs.id",
                                                                             ondelete="CASCADE"), index=True)
    job_type: Mapped[str] = mapped_column(String, nullable=False)
    stage: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, default="PENDING", nullable=False, index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    message: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    locked_by: Mapped[str | None] = mapped_column(String)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GeneratedAsset(Base):
    __tablename__ = "generated_assets"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _owner()
    movie_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("movies.id", ondelete="CASCADE"), index=True)
    scene_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("scenes.id", ondelete="CASCADE"), index=True)
    character_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("characters.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("generation_jobs.id", ondelete="SET NULL"))
    asset_type: Mapped[str] = mapped_column(String, nullable=False)
    storage_path: Mapped[str] = mapped_column(String, nullable=False)
    mime_type: Mapped[str] = mapped_column(String, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    duration_sec: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    provider: Mapped[str] = mapped_column(String, nullable=False)
    model: Mapped[str | None] = mapped_column(String)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    prompt: Mapped[str | None] = mapped_column(Text)
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONType, default=dict, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CharacterReference(Base):
    __tablename__ = "character_references"
    id: Mapped[uuid.UUID] = _uuid_pk()
    character_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("characters.id", ondelete="CASCADE"),
                                                    nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = _owner()
    asset_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("generated_assets.id", ondelete="CASCADE"),
                                                nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    asset: Mapped[GeneratedAsset] = relationship()


class MovieRender(TimestampMixin, Base):
    __tablename__ = "movie_renders"
    id: Mapped[uuid.UUID] = _uuid_pk()
    movie_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("movies.id", ondelete="CASCADE"), nullable=False,
                                                index=True)
    user_id: Mapped[uuid.UUID] = _owner()
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("generation_jobs.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String, default="pending", nullable=False)
    video_path: Mapped[str | None] = mapped_column(String)
    subtitle_path: Mapped[str | None] = mapped_column(String)
    poster_path: Mapped[str | None] = mapped_column(String)
    thumbnail_path: Mapped[str | None] = mapped_column(String)
    duration_sec: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String)
    probe: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    includes_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UsageRecord(Base):
    __tablename__ = "usage_records"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _owner()
    movie_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("movies.id", ondelete="SET NULL"), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("generation_jobs.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String, nullable=False)
    operation: Mapped[str] = mapped_column(String, nullable=False)
    model: Mapped[str | None] = mapped_column(String)
    units: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=0, nullable=False)
    unit_type: Mapped[str] = mapped_column(String, nullable=False)
    cost_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CreditTransaction(Base):
    __tablename__ = "credit_transactions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _owner()
    movie_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("movies.id", ondelete="SET NULL"))
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CopyrightReport(TimestampMixin, Base):
    __tablename__ = "copyright_reports"
    id: Mapped[uuid.UUID] = _uuid_pk()
    reporter_name: Mapped[str] = mapped_column(String, nullable=False)
    reporter_email: Mapped[str] = mapped_column(String, nullable=False)
    work_title: Mapped[str] = mapped_column(String, nullable=False)
    content_reference: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    sworn_statement: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(String, default="open", nullable=False)
    resolution_notes: Mapped[str | None] = mapped_column(Text)
