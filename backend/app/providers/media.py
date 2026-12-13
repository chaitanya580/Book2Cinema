"""Media provider interfaces and the real (paid) adapters: Replicate (image, video) and
ElevenLabs (voice, music, sound effects)."""
from __future__ import annotations

import base64
import logging
import time
from abc import abstractmethod
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.core.logging import log
from app.providers.base import (MediaResult, PermanentProviderError, Provider, TransientProviderError, Usage,
                                call_with_retries, classify_http_error, require)
from app.services import costs

logger = logging.getLogger("b2c.media")


# --------------------------------------------------------------------------- interfaces
class ImageProvider(Provider):
    @abstractmethod
    def generate(self, *, prompt: str, out: Path, aspect_ratio: str, reference_images: list[Path],
                 operation: str, title: str = "", subtitle: str = "") -> MediaResult: ...


class VideoProvider(Provider):
    @abstractmethod
    def generate(self, *, prompt: str, start_image: Path, out: Path, duration_sec: float, aspect_ratio: str,
                 motion_hint: int = 0) -> MediaResult: ...


class VoiceProvider(Provider):
    @abstractmethod
    def synthesize(self, *, text: str, voice: str, out: Path, operation: str = "voice") -> MediaResult: ...

    @abstractmethod
    def pick_voice(self, name: str, description: str) -> str: ...


class MusicProvider(Provider):
    @abstractmethod
    def compose(self, *, prompt: str, seconds: float, out: Path) -> MediaResult: ...


class SFXProvider(Provider):
    @abstractmethod
    def generate(self, *, prompt: str, seconds: float, out: Path) -> MediaResult: ...


def _data_uri(path: Path) -> str:
    mime = "image/png" if path.suffix == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


# --------------------------------------------------------------------------- Replicate
class ReplicateClient:
    API = "https://api.replicate.com/v1"

    def __init__(self, token: str, timeout: float, poll_timeout: float,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.http = httpx.Client(timeout=timeout, transport=transport,
                                 headers={"Authorization": f"Bearer {token}", "Prefer": "wait=60"})
        self.poll_timeout = poll_timeout

    def run(self, model: str, inputs: dict) -> str:
        """Create a prediction on an official model and wait for its output URL."""
        def create() -> dict:
            r = self.http.post(f"{self.API}/models/{model}/predictions", json={"input": inputs})
            if r.status_code >= 300:
                raise classify_http_error("replicate", r)
            return r.json()

        pred = call_with_retries(create, provider="replicate")
        deadline = time.monotonic() + self.poll_timeout
        while pred.get("status") not in ("succeeded", "failed", "canceled"):
            if time.monotonic() > deadline:
                raise TransientProviderError("replicate prediction timed out")
            time.sleep(3)
            r = call_with_retries(lambda: self.http.get(pred["urls"]["get"]), provider="replicate")
            if r.status_code >= 300:
                raise classify_http_error("replicate", r)
            pred = r.json()
        if pred["status"] != "succeeded":
            err = str(pred.get("error") or pred["status"])
            if "nsfw" in err.lower() or "safety" in err.lower() or "invalid" in err.lower():
                raise PermanentProviderError(f"replicate: {err[:200]}")
            raise TransientProviderError(f"replicate: {err[:200]}")
        output = pred.get("output")
        url = output[0] if isinstance(output, list) else output
        if not isinstance(url, str):
            raise PermanentProviderError("replicate returned no output")
        return url

    def download(self, url: str, out: Path) -> Path:
        out.parent.mkdir(parents=True, exist_ok=True)
        r = call_with_retries(lambda: self.http.get(url, follow_redirects=True), provider="replicate")
        if r.status_code >= 300:
            raise classify_http_error("replicate", r)
        out.write_bytes(r.content)
        return out


class ReplicateImage(ImageProvider):
    name = "replicate"

    def __init__(self, client: ReplicateClient, model: str) -> None:
        self.client, self.model = client, model

    def describe(self) -> dict:
        return {"provider": "Replicate", "model": self.model, "simulated": False}

    def generate(self, *, prompt: str, out: Path, aspect_ratio: str, reference_images: list[Path],
                 operation: str, title: str = "", subtitle: str = "") -> MediaResult:
        require(prompt, "prompt")
        started = time.monotonic()
        inputs: dict = {"prompt": prompt[:2000], "aspect_ratio": aspect_ratio, "output_format": "png"}
        refs = [p for p in reference_images if p.exists()]
        if refs:
            # Kontext-style models condition on a reference image to keep characters consistent.
            inputs["input_image"] = _data_uri(refs[0])
        url = self.client.run(self.model, inputs)
        self.client.download(url, out)
        return MediaResult(out, "image/png", Usage(self.name, operation, self.model, 1, "images",
                                                   costs.image_cost(False), int((time.monotonic() - started) * 1000)),
                           provider=self.name, model=self.model, metadata={"references_used": len(refs)})


class ReplicateVideo(VideoProvider):
    name = "replicate"

    def __init__(self, client: ReplicateClient, model: str) -> None:
        self.client, self.model = client, model

    def describe(self) -> dict:
        return {"provider": "Replicate", "model": self.model, "simulated": False}

    def generate(self, *, prompt: str, start_image: Path, out: Path, duration_sec: float, aspect_ratio: str,
                 motion_hint: int = 0) -> MediaResult:
        require(prompt, "prompt")
        if not start_image.exists():
            raise PermanentProviderError("video generation needs the storyboard start frame")
        billed = costs.video_billed_seconds(duration_sec)
        started = time.monotonic()
        url = self.client.run(self.model, {"prompt": prompt[:2000], "start_image": _data_uri(start_image),
                                           "duration": billed, "aspect_ratio": aspect_ratio,
                                           "negative_prompt": "text, watermark, distorted faces, extra limbs"})
        self.client.download(url, out)
        return MediaResult(out, "video/mp4", Usage(self.name, "video_clip", self.model, billed, "seconds",
                                                   costs.video_cost(billed, False),
                                                   int((time.monotonic() - started) * 1000)),
                           duration_sec=billed, provider=self.name, model=self.model)


# --------------------------------------------------------------------------- ElevenLabs
ELEVEN_VOICES = {
    # A few of ElevenLabs' default library voices. Users can paste any voice ID in the character studio.
    "male_mature": "JBFqnCBsd6RMkjVDRZzb",
    "male_young": "TX3LPaxmHKxFdv7VOQHJ",
    "female_mature": "XrExE9yKIg1WjnnlVkGX",
    "female_young": "EXAVITQu4vr4xnSDxMaL",
    "child": "pFZP5JQG7iQjIQuC4Bku",
    "narrator": "JBFqnCBsd6RMkjVDRZzb",
}


def classify_voice(description: str) -> str:
    d = description.lower()
    female = any(w in d for w in ("female", "woman", "girl", "her ", "she", "wife", "mother", "queen", "lady"))
    young = any(w in d for w in ("young", "child", "boy", "girl", "teen", "tiny", "small", "high-pitched", "elf"))
    if any(w in d for w in ("child", "tiny", "elf", "high-pitched")):
        return "child"
    return f"{'female' if female else 'male'}_{'young' if young else 'mature'}"


class ElevenLabsClient:
    API = "https://api.elevenlabs.io/v1"

    def __init__(self, key: str, timeout: float, transport: httpx.BaseTransport | None = None) -> None:
        self.http = httpx.Client(timeout=timeout, transport=transport, headers={"xi-api-key": key})

    def post_audio(self, path: str, body: dict, out: Path, params: dict | None = None) -> Path:
        def call() -> bytes:
            r = self.http.post(f"{self.API}{path}", json=body, params=params or {})
            if r.status_code >= 300:
                raise classify_http_error("elevenlabs", r)
            if not r.content:
                raise TransientProviderError("elevenlabs returned empty audio")
            return r.content
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(call_with_retries(call, provider="elevenlabs"))
        return out


class ElevenLabsVoice(VoiceProvider):
    name = "elevenlabs"

    def __init__(self, client: ElevenLabsClient, model: str, narrator: str) -> None:
        self.client, self.model, self.narrator = client, model, narrator

    def describe(self) -> dict:
        return {"provider": "ElevenLabs", "model": self.model, "simulated": False}

    def pick_voice(self, name: str, description: str) -> str:
        return ELEVEN_VOICES[classify_voice(f"{name} {description}")]

    def synthesize(self, *, text: str, voice: str, out: Path, operation: str = "voice") -> MediaResult:
        require(text, "text")
        if len(text) > 5000:
            raise PermanentProviderError("voice line too long (5000 characters max)")
        started = time.monotonic()
        self.client.post_audio(f"/text-to-speech/{voice or self.narrator}",
                               {"text": text, "model_id": self.model,
                                "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}},
                               out, params={"output_format": "mp3_44100_128"})
        return MediaResult(out, "audio/mpeg", Usage(self.name, operation, self.model, len(text), "characters",
                                                    costs.tts_cost(len(text), False),
                                                    int((time.monotonic() - started) * 1000)),
                           provider=self.name, model=self.model)


class ElevenLabsMusic(MusicProvider):
    name = "elevenlabs"

    def __init__(self, client: ElevenLabsClient) -> None:
        self.client = client

    def describe(self) -> dict:
        return {"provider": "ElevenLabs Music", "model": "music_v1", "simulated": False}

    def compose(self, *, prompt: str, seconds: float, out: Path) -> MediaResult:
        seconds = max(10.0, min(seconds, 300.0))
        started = time.monotonic()
        self.client.post_audio("/music", {"prompt": prompt[:1500], "music_length_ms": int(seconds * 1000)}, out,
                               params={"output_format": "mp3_44100_128"})
        return MediaResult(out, "audio/mpeg", Usage(self.name, "music", "music_v1", seconds, "seconds",
                                                    costs.music_cost(seconds, False),
                                                    int((time.monotonic() - started) * 1000)),
                           duration_sec=seconds, provider=self.name, model="music_v1")


class ElevenLabsSFX(SFXProvider):
    name = "elevenlabs"

    def __init__(self, client: ElevenLabsClient) -> None:
        self.client = client

    def describe(self) -> dict:
        return {"provider": "ElevenLabs Sound Effects", "model": "sound-generation", "simulated": False}

    def generate(self, *, prompt: str, seconds: float, out: Path) -> MediaResult:
        seconds = max(1.0, min(seconds, 22.0))
        started = time.monotonic()
        self.client.post_audio("/sound-generation", {"text": prompt[:450], "duration_seconds": seconds}, out)
        return MediaResult(out, "audio/mpeg", Usage(self.name, "sfx", "sound-generation", seconds, "seconds",
                                                    costs.sfx_cost(seconds, False),
                                                    int((time.monotonic() - started) * 1000)),
                           duration_sec=seconds, provider=self.name, model="sound-generation")


def log_provider(event: str, **ctx) -> None:
    log(logger, logging.INFO, event, **ctx)


def settings_timeout() -> float:
    return get_settings().provider_timeout_seconds
