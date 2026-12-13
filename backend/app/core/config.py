"""Application settings. Every secret comes from the environment; see .env.example."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"),
                                      env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    app_secret: str = Field(default="dev-insecure-secret-change-me", min_length=16)
    public_api_url: str = "http://localhost:8000"
    frontend_origins: str = "http://localhost:3000"
    log_level: str = "INFO"

    # database
    database_url: str = f"sqlite:///{BACKEND_DIR / 'data' / 'book2cinema.db'}"
    db_auto_create: bool = True  # SQLite/dev only. Postgres/Supabase uses supabase/migrations.

    # auth: "supabase" verifies Supabase JWTs; "local" is a self-contained email/password adapter
    auth_mode: Literal["local", "supabase"] = "local"
    supabase_url: str = ""
    supabase_jwt_secret: str = ""          # legacy HS256 projects
    supabase_service_role_key: str = ""    # storage access from the backend only
    admin_emails: str = ""                 # comma-separated bootstrap admins
    local_jwt_ttl_minutes: int = 60 * 24 * 7

    # storage
    storage_backend: Literal["local", "supabase"] = "local"
    storage_bucket: str = "book2cinema"
    local_storage_dir: Path = BACKEND_DIR / "data" / "storage"
    signed_url_ttl_seconds: int = 3600
    work_dir: Path = BACKEND_DIR / "data" / "work"

    # "auto": each stage uses its real provider when its key is set, otherwise the labelled demo adapter.
    # "ai": every key is required; no demo adapter and no heuristic analysis is ever used (start-up fails
    #       if a key is missing). "demo": demo adapters everywhere, even if keys are set (free UI testing).
    production_mode: Literal["auto", "ai", "demo"] = "auto"
    # AI providers (all optional in "auto" mode: missing keys => clearly-labelled demo providers)
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    replicate_api_token: str = ""
    replicate_image_model: str = "black-forest-labs/flux-kontext-pro"
    # used when a scene has two or more approved character references ("" = always single-reference)
    replicate_multi_image_model: str = "flux-kontext-apps/multi-image-kontext-pro"
    # video: "auto" = Replicate when REPLICATE_API_TOKEN is set, else the labelled demo renderer
    video_provider: Literal["auto", "replicate", "demo"] = "auto"
    replicate_video_model: str = "kwaivgi/kling-v2.1"
    replicate_video_mode: Literal["standard", "pro"] = "standard"
    # input field names for a Replicate image-to-video model that has no built-in mapping
    replicate_video_image_field: str = "start_image"
    replicate_video_durations: str = "5,10"
    elevenlabs_api_key: str = ""
    elevenlabs_model: str = "eleven_multilingual_v2"
    elevenlabs_music_model: str = "music_v1"
    elevenlabs_narrator_voice: str = "JBFqnCBsd6RMkjVDRZzb"
    provider_timeout_seconds: float = 120.0
    video_poll_timeout_seconds: float = 900.0

    # limits
    max_upload_mb: int = 25
    max_book_words: int = 400_000
    max_pdf_pages: int = 1500
    chunk_words: int = 6000
    max_scenes: int = 24
    min_scenes: int = 3
    max_job_retries: int = 3
    max_regenerations_per_scene: int = 5
    signup_credits: int = 500
    rate_limit_per_minute: int = 60
    upload_rate_limit_per_hour: int = 20

    # rendering
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    burn_subtitles: bool = True
    render_fps: int = 24

    # worker
    run_worker_in_api: bool = False
    worker_poll_seconds: float = 1.0
    job_lock_timeout_seconds: int = 900

    @field_validator("local_storage_dir", "work_dir", mode="after")
    @classmethod
    def _abs(cls, v: Path) -> Path:
        return v if v.is_absolute() else (BACKEND_DIR / v)

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origins.split(",") if o.strip()]

    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

    def validate_production(self) -> list[str]:
        problems = []
        if self.production_mode == "ai":
            for var, val in (("ANTHROPIC_API_KEY", self.anthropic_api_key),
                             ("REPLICATE_API_TOKEN", self.replicate_api_token),
                             ("ELEVENLABS_API_KEY", self.elevenlabs_api_key)):
                if not val:
                    problems.append(f"PRODUCTION_MODE=ai requires {var}")
            if self.video_provider == "demo":
                problems.append("PRODUCTION_MODE=ai cannot use VIDEO_PROVIDER=demo")
        if self.app_env == "production":
            if self.app_secret.startswith("dev-"):
                problems.append("APP_SECRET must be set to a strong random value in production")
            if self.is_sqlite:
                problems.append("DATABASE_URL must point at Postgres (Supabase) in production")
            if self.auth_mode == "supabase" and not self.supabase_url:
                problems.append("SUPABASE_URL is required when AUTH_MODE=supabase")
            if self.storage_backend == "supabase" and not self.supabase_service_role_key:
                problems.append("SUPABASE_SERVICE_ROLE_KEY is required when STORAGE_BACKEND=supabase")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
