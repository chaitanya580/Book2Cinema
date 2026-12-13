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
        return {"demo_mode": self.any_simulated, "stages": stages}


@lru_cache
def get_providers() -> Providers:
    s = get_settings()
    rep = ReplicateClient(s.replicate_api_token, s.provider_timeout_seconds, s.video_poll_timeout_seconds) \
        if s.replicate_api_token else None
    el = ElevenLabsClient(s.elevenlabs_api_key, s.provider_timeout_seconds) if s.elevenlabs_api_key else None
    return Providers(
        llm=get_llm(),
        image=ReplicateImage(rep, s.replicate_image_model) if rep else DemoImage(),
        video=ReplicateVideo(rep, s.replicate_video_model) if rep else DemoVideo(),
        voice=ElevenLabsVoice(el, s.elevenlabs_model, s.elevenlabs_narrator_voice) if el else DemoVoice(),
        music=ElevenLabsMusic(el) if el else DemoMusic(),
        sfx=ElevenLabsSFX(el) if el else DemoSFX(),
    )
