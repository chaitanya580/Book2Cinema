"""Chooses a real adapter when its credentials exist, otherwise the labelled demo adapter."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from app.core.config import get_settings
from app.providers.demo import DemoImage, DemoMusic, DemoSFX, DemoVideo, DemoVoice
from app.providers.llm import LLMProvider, get_llm
from app.providers.media import (ElevenLabsClient, ElevenLabsMusic, ElevenLabsSFX, ElevenLabsVoice, ImageProvider,
                                 MusicProvider, ReplicateClient, ReplicateImage, ReplicateVideo, SFXProvider,
                                 VideoProvider, VoiceProvider)


@dataclass
class Providers:
    llm: LLMProvider | None
    image: ImageProvider
    video: VideoProvider
    voice: VoiceProvider
    music: MusicProvider
    sfx: SFXProvider
    replicate: ReplicateClient | None = None
    elevenlabs: ElevenLabsClient | None = None

    @property
    def any_simulated(self) -> bool:
        return self.llm is None or any(p.is_simulated for p in (self.image, self.video, self.voice, self.music,
                                                                   self.sfx))

    def status(self) -> dict:
        llm = self.llm.describe() if self.llm else {"provider": "Heuristic text analysis (non-AI)", "model": None,
                                                    "simulated": True}
        stages = {"story": llm, "image": self.image.describe(), "video": self.video.describe(),
                  "voice": self.voice.describe(), "music": self.music.describe(), "sfx": self.sfx.describe()}
        missing = {
            "story": "ANTHROPIC_API_KEY", "image": "REPLICATE_API_TOKEN", "video": "REPLICATE_API_TOKEN",
            "voice": "ELEVENLABS_API_KEY", "music": "ELEVENLABS_API_KEY", "sfx": "ELEVENLABS_API_KEY",
        }
        for k, v in stages.items():
            v["requires"] = missing[k] if v["simulated"] else None
        return {"demo_mode": self.any_simulated, "production_mode": get_settings().production_mode,
                "stages": stages}


def _video(s, rep: ReplicateClient | None) -> VideoProvider:  # noqa: ANN001
    """Video adapter registry. To add a provider, implement ``VideoProvider`` and add a branch here."""
    choice = s.video_provider
    if choice == "demo" or (choice == "auto" and rep is None):
        return DemoVideo()
    if choice in ("replicate", "auto"):
        if rep is None:
            raise RuntimeError("VIDEO_PROVIDER=replicate needs REPLICATE_API_TOKEN")
        durations = tuple(int(x) for x in s.replicate_video_durations.split(",") if x.strip())
        return ReplicateVideo(rep, s.replicate_video_model, s.replicate_video_mode, s.replicate_video_image_field,
                              durations or (5, 10))
    raise RuntimeError(f"unknown VIDEO_PROVIDER {choice!r}")


@lru_cache
def get_providers() -> Providers:
    s = get_settings()
    if s.production_mode == "ai":
        missing = [p for p in s.validate_production() if p.startswith("PRODUCTION_MODE=ai")]
        if missing:
            raise RuntimeError("; ".join(missing))
    if s.production_mode == "demo":
        return Providers(llm=None, image=DemoImage(), video=DemoVideo(), voice=DemoVoice(), music=DemoMusic(),
                         sfx=DemoSFX())
    rep = ReplicateClient(s.replicate_api_token, s.provider_timeout_seconds, s.video_poll_timeout_seconds) \
        if s.replicate_api_token else None
    el = ElevenLabsClient(s.elevenlabs_api_key, s.provider_timeout_seconds) if s.elevenlabs_api_key else None
    return Providers(
        llm=get_llm(),
        image=ReplicateImage(rep, s.replicate_image_model, s.replicate_multi_image_model) if rep else DemoImage(),
        video=_video(s, rep),
        voice=ElevenLabsVoice(el, s.elevenlabs_model, s.elevenlabs_narrator_voice) if el else DemoVoice(),
        music=ElevenLabsMusic(el, s.elevenlabs_music_model) if el else DemoMusic(),
        sfx=ElevenLabsSFX(el) if el else DemoSFX(),
        replicate=rep, elevenlabs=el,
    )


def check_providers(p: Providers) -> dict:
    """Cheap authenticated requests per configured provider. Generates nothing and costs nothing."""
    out = {}
    out["anthropic"] = p.llm.check() if p.llm is not None and hasattr(p.llm, "check") else \
        {"ok": None, "detail": "Not configured (set ANTHROPIC_API_KEY). Story stages use the non-AI analyser."}
    out["replicate"] = p.replicate.check() if p.replicate else \
        {"ok": None, "detail": "Not configured (set REPLICATE_API_TOKEN). Images and video are demo placeholders."}
    out["elevenlabs"] = p.elevenlabs.check() if p.elevenlabs else \
        {"ok": None, "detail": "Not configured (set ELEVENLABS_API_KEY). Voices, music and SFX are demo audio."}
    return out
