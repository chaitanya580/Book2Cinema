"""Media provider interfaces and the real (paid) adapters: Replicate (image, video) and
ElevenLabs (voice, music, sound effects)."""
from __future__ import annotations

import base64
import contextvars
import hashlib
import json
import logging
import time
from abc import abstractmethod
from pathlib import Path
from typing import Protocol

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
                 operation: str, title: str = "", subtitle: str = "",
                 reference_labels: list[str] | None = None) -> MediaResult: ...


class VideoProvider(Provider):
    @abstractmethod
    def generate(self, *, prompt: str, start_image: Path, out: Path, duration_sec: float, aspect_ratio: str,
                 motion_hint: int = 0) -> MediaResult: ...


class VoiceProvider(Provider):
    @abstractmethod
    def synthesize(self, *, text: str, voice: str, out: Path, operation: str = "voice") -> MediaResult: ...

    @abstractmethod
    def pick_voice(self, name: str, description: str) -> str: ...

    def list_voices(self) -> list[dict]:
        """Voices a user can choose from: [{"id", "name", "description"}]."""
        return []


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
class PredictionStore(Protocol):
    """Remembers which Replicate prediction a job already paid for, so a retry collects it instead of
    creating (and paying for) a new one."""
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, prediction_id: str) -> None: ...


# Set by the job runner for the duration of one job (see app.jobs.handlers.run_job).
prediction_store: contextvars.ContextVar[PredictionStore | None] = contextvars.ContextVar("prediction_store",
                                                                                          default=None)


def prediction_key(model: str, inputs: dict) -> str:
    blob = json.dumps({"model": model, "input": inputs}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:32]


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

        store = prediction_store.get()
        key = prediction_key(model, inputs)
        pred = self._resume(store.get(key)) if store else None
        if pred is None:
            pred = call_with_retries(create, provider="replicate")
            if store and pred.get("id"):
                store.set(key, pred["id"])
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

    def _resume(self, prediction_id: str | None) -> dict | None:
        """The earlier prediction for the same request, unless it failed or no longer exists."""
        if not prediction_id:
            return None
        try:
            r = self.http.get(f"{self.API}/predictions/{prediction_id}")
        except httpx.HTTPError:
            return None
        if r.status_code >= 300:
            return None
        pred = r.json()
        if pred.get("status") in ("failed", "canceled"):
            return None
        log(logger, logging.INFO, "resuming replicate prediction", status=pred.get("status"))
        return pred

    def check(self) -> dict:
        """Verifies the token without running a model (GET /v1/account)."""
        try:
            r = self.http.get(f"{self.API}/account")
        except httpx.HTTPError as e:
            return {"ok": False, "detail": f"Could not reach Replicate: {e.__class__.__name__}"}
        if r.status_code in (401, 403):
            return {"ok": False, "detail": "The API token was rejected."}
        if r.status_code >= 300:
            return {"ok": False, "detail": f"Replicate returned HTTP {r.status_code}."}
        return {"ok": True, "detail": f"Token accepted for account '{r.json().get('username', '?')}'."}

    def download(self, url: str, out: Path) -> Path:
        out.parent.mkdir(parents=True, exist_ok=True)
        r = call_with_retries(lambda: self.http.get(url, follow_redirects=True), provider="replicate")
        if r.status_code >= 300:
            raise classify_http_error("replicate", r)
        out.write_bytes(r.content)
        return out


class ReplicateImage(ImageProvider):
    """FLUX Kontext on Replicate. One approved character reference → ``input_image`` on the single-image
    model; two or more → ``input_image_1``/``input_image_2`` on the multi-image model, so both characters in a
    two-hander keep their approved look. Kontext models accept at most two references; any further characters
    are described in the prompt only, and the asset records that."""
    name = "replicate"

    def __init__(self, client: ReplicateClient, model: str, multi_model: str = "") -> None:
        self.client, self.model, self.multi_model = client, model, multi_model

    def describe(self) -> dict:
        return {"provider": "Replicate", "model": self.model, "multi_reference_model": self.multi_model or None,
                "simulated": False}

    def generate(self, *, prompt: str, out: Path, aspect_ratio: str, reference_images: list[Path],
                 operation: str, title: str = "", subtitle: str = "",
                 reference_labels: list[str] | None = None) -> MediaResult:
        require(prompt, "prompt")
        started = time.monotonic()
        refs = [p for p in reference_images if p.exists()]
        labels = (reference_labels or [])[: len(refs)]
        model = self.model
        inputs: dict = {"aspect_ratio": aspect_ratio, "output_format": "png"}
        used = refs[:1]
        if len(refs) >= 2 and self.multi_model:
            model, used = self.multi_model, refs[:2]
            inputs["input_image_1"], inputs["input_image_2"] = _data_uri(used[0]), _data_uri(used[1])
        elif refs:
            inputs["input_image"] = _data_uri(used[0])
        if used and labels:
            who = "; ".join(f"reference image {i + 1} shows {lab}" for i, lab in enumerate(labels[: len(used)]))
            prompt = f"{prompt}\nKeep each character's face, hair and costume identical to the references ({who})."
        inputs["prompt"] = prompt[:2000]
        url = self.client.run(model, inputs)
        self.client.download(url, out)
        return MediaResult(out, "image/png", Usage(self.name, operation, model, 1, "images",
                                                   costs.image_cost(False), int((time.monotonic() - started) * 1000)),
                           provider=self.name, model=model,
                           metadata={"references_used": len(used), "references_available": len(refs),
                                     "references_prompt_only": labels[len(used):]})


VIDEO_MODEL_INPUTS = {
    # Known Replicate image-to-video models: input field names and the clip lengths they accept.
    "kwaivgi/kling-v2.1": {"image_field": "start_image", "durations": (5, 10), "mode": True, "negative": True},
}


class ReplicateVideo(VideoProvider):
    """Image-to-video on Replicate, conditioned on the approved storyboard frame (which itself carries the
    character references). Models listed in ``VIDEO_MODEL_INPUTS`` use their documented inputs; any other
    model uses the field names configured in REPLICATE_VIDEO_IMAGE_FIELD / REPLICATE_VIDEO_DURATIONS."""
    name = "replicate"

    def __init__(self, client: ReplicateClient, model: str, mode: str = "standard", image_field: str = "start_image",
                 durations: tuple[int, ...] = (5, 10)) -> None:
        self.client, self.model, self.mode = client, model, mode
        known = VIDEO_MODEL_INPUTS.get(model)
        self.spec = known or {"image_field": image_field, "durations": durations, "mode": False, "negative": False}

    def describe(self) -> dict:
        return {"provider": "Replicate", "model": self.model, "simulated": False,
                "input_mapping": "built-in" if self.model in VIDEO_MODEL_INPUTS else "configured"}

    def billed_seconds(self, duration_sec: float) -> int:
        allowed = sorted(self.spec["durations"])
        return next((d for d in allowed if duration_sec <= d + 0.5), allowed[-1])

    def generate(self, *, prompt: str, start_image: Path, out: Path, duration_sec: float, aspect_ratio: str,
                 motion_hint: int = 0) -> MediaResult:
        require(prompt, "prompt")
        if not start_image.exists():
            raise PermanentProviderError("video generation needs the storyboard start frame")
        billed = self.billed_seconds(duration_sec)
        started = time.monotonic()
        # aspect ratio follows the start frame, which was generated at the movie's aspect ratio
        inputs: dict = {"prompt": prompt[:2000], self.spec["image_field"]: _data_uri(start_image), "duration": billed}
        if self.spec["mode"]:
            inputs["mode"] = self.mode
        if self.spec["negative"]:
            inputs["negative_prompt"] = "text, watermark, distorted faces, extra limbs, changing costume"
        url = self.client.run(self.model, inputs)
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

    def get_json(self, path: str) -> dict:
        r = call_with_retries(lambda: self.http.get(f"{self.API}{path}"), provider="elevenlabs")
        if r.status_code >= 300:
            raise classify_http_error("elevenlabs", r)
        return r.json()

    def check(self) -> dict:
        """Verifies the key without generating audio (GET /v1/user)."""
        try:
            r = self.http.get(f"{self.API}/user")
        except httpx.HTTPError as e:
            return {"ok": False, "detail": f"Could not reach ElevenLabs: {e.__class__.__name__}"}
        if r.status_code in (401, 403):
            return {"ok": False, "detail": "The API key was rejected."}
        if r.status_code >= 300:
            return {"ok": False, "detail": f"ElevenLabs returned HTTP {r.status_code}."}
        sub = r.json().get("subscription") or {}
        left = None
        if "character_limit" in sub and "character_count" in sub:
            left = sub["character_limit"] - sub["character_count"]
        return {"ok": True, "detail": "Key accepted." + (f" {left:,} characters left this period." if left is not
                                                          None else "")}

    def post_json(self, path: str, body: dict, params: dict | None = None) -> dict:
        def call() -> dict:
            r = self.http.post(f"{self.API}{path}", json=body, params=params or {})
            if r.status_code >= 300:
                raise classify_http_error("elevenlabs", r)
            try:
                return r.json()
            except ValueError as e:
                raise TransientProviderError("elevenlabs returned a malformed JSON response") from e
        return call_with_retries(call, provider="elevenlabs")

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

    def list_voices(self) -> list[dict]:
        data = self.client.get_json("/voices")
        out = []
        for v in data.get("voices", [])[:200]:
            labels = v.get("labels") or {}
            desc = ", ".join(str(x) for x in (labels.get("gender"), labels.get("age"), labels.get("accent"),
                                              labels.get("description") or labels.get("use_case")) if x)
            out.append({"id": v.get("voice_id"), "name": v.get("name"), "description": desc})
        return [v for v in out if v["id"]]

    def synthesize(self, *, text: str, voice: str, out: Path, operation: str = "voice") -> MediaResult:
        """Text-to-speech with character timings (``/with-timestamps``), so subtitles can be cut where each
        word is actually spoken. Request and response shapes follow the official elevenlabs-python SDK
        (``convert_with_timestamps``: ``audio_base64`` + ``alignment``)."""
        require(text, "text")
        if len(text) > 5000:
            raise PermanentProviderError("voice line too long (5000 characters max)")
        started = time.monotonic()
        data = self.client.post_json(f"/text-to-speech/{voice or self.narrator}/with-timestamps",
                                     {"text": text, "model_id": self.model,
                                      "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}},
                                     params={"output_format": "mp3_44100_128"})
        try:
            audio = base64.b64decode(data.get("audio_base64") or "", validate=True)
        except ValueError as e:
            raise TransientProviderError("elevenlabs returned undecodable audio") from e
        if not audio:
            raise TransientProviderError("elevenlabs returned empty audio")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(audio)
        meta: dict = {}
        al = data.get("alignment") or {}
        if al.get("characters") and al.get("character_start_times_seconds"):
            from app.services.subtitles import words_from_alignment
            meta["words"] = words_from_alignment(al["characters"], al["character_start_times_seconds"],
                                                 al.get("character_end_times_seconds") or
                                                 al["character_start_times_seconds"])
        return MediaResult(out, "audio/mpeg", Usage(self.name, operation, self.model, len(text), "characters",
                                                    costs.tts_cost(len(text), False),
                                                    int((time.monotonic() - started) * 1000)),
                           provider=self.name, model=self.model, metadata=meta)


class ElevenLabsMusic(MusicProvider):
    name = "elevenlabs"

    def __init__(self, client: ElevenLabsClient, model: str = "music_v1") -> None:
        self.client, self.model = client, model

    def describe(self) -> dict:
        return {"provider": "ElevenLabs Music", "model": self.model, "simulated": False}

    def compose(self, *, prompt: str, seconds: float, out: Path) -> MediaResult:
        # POST /v1/music: music_length_ms must be 3,000-600,000; force_instrumental keeps vocals off the score
        seconds = max(10.0, min(seconds, 600.0))
        started = time.monotonic()
        self.client.post_audio("/music", {"prompt": prompt[:1500], "music_length_ms": int(seconds * 1000),
                                          "model_id": self.model, "force_instrumental": True}, out,
                               params={"output_format": "mp3_44100_128"})
        return MediaResult(out, "audio/mpeg", Usage(self.name, "music", self.model, seconds, "seconds",
                                                    costs.music_cost(seconds, False),
                                                    int((time.monotonic() - started) * 1000)),
                           duration_sec=seconds, provider=self.name, model=self.model)


class ElevenLabsSFX(SFXProvider):
    name = "elevenlabs"

    def __init__(self, client: ElevenLabsClient) -> None:
        self.client = client

    def describe(self) -> dict:
        return {"provider": "ElevenLabs Sound Effects", "model": "sound-generation", "simulated": False}

    def generate(self, *, prompt: str, seconds: float, out: Path) -> MediaResult:
        # POST /v1/sound-generation: duration_seconds must be 0.5-30
        seconds = max(1.0, min(seconds, 30.0))
        started = time.monotonic()
        self.client.post_audio("/sound-generation", {"text": prompt[:450], "duration_seconds": seconds,
                                                     "prompt_influence": 0.4}, out,
                               params={"output_format": "mp3_44100_128"})
        return MediaResult(out, "audio/mpeg", Usage(self.name, "sfx", "sound-generation", seconds, "seconds",
                                                    costs.sfx_cost(seconds, False),
                                                    int((time.monotonic() - started) * 1000)),
                           duration_sec=seconds, provider=self.name, model="sound-generation")


def log_provider(event: str, **ctx) -> None:
    log(logger, logging.INFO, event, **ctx)


def settings_timeout() -> float:
    return get_settings().provider_timeout_seconds
