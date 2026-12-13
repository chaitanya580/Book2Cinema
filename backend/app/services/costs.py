"""Pricing table + production cost estimation.

Prices are ESTIMATES in US cents, tuned to public list prices at the time of writing. Edit
``PRICING`` (or override via env in a future admin UI) to match your negotiated contracts.
1 credit = 1 cent. Demo providers always cost 0.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass

PRICING = {
    # Claude (per million tokens, cents)
    "anthropic.input_per_mtok": 400,
    "anthropic.output_per_mtok": 2000,
    # Replicate image model (per image)
    "replicate.image": 4,
    # Replicate image-to-video model (per second of output)
    "replicate.video_per_sec": 6,
    # ElevenLabs
    "elevenlabs.tts_per_1k_chars": 30,
    "elevenlabs.music_per_sec": 2,
    "elevenlabs.sfx_per_sec": 1,
}


def llm_cost_cents(input_tokens: int, output_tokens: int) -> int:
    return math.ceil(input_tokens * PRICING["anthropic.input_per_mtok"] / 1_000_000
                     + output_tokens * PRICING["anthropic.output_per_mtok"] / 1_000_000)


def image_cost(simulated: bool) -> int:
    return 0 if simulated else PRICING["replicate.image"]


def video_cost(seconds: float, simulated: bool) -> int:
    return 0 if simulated else math.ceil(seconds * PRICING["replicate.video_per_sec"])


def tts_cost(chars: int, simulated: bool) -> int:
    return 0 if simulated else math.ceil(chars * PRICING["elevenlabs.tts_per_1k_chars"] / 1000)


def music_cost(seconds: float, simulated: bool) -> int:
    return 0 if simulated else math.ceil(seconds * PRICING["elevenlabs.music_per_sec"])


def sfx_cost(seconds: float, simulated: bool) -> int:
    return 0 if simulated else math.ceil(seconds * PRICING["elevenlabs.sfx_per_sec"])


@dataclass
class SceneEstimate:
    scene_id: str
    scene_number: int
    title: str
    duration_sec: float
    image_cents: int
    video_cents: int
    voice_cents: int
    sfx_cents: int

    @property
    def total(self) -> int:
        return self.image_cents + self.video_cents + self.voice_cents + self.sfx_cents


@dataclass
class ProductionEstimate:
    scenes: list[SceneEstimate]
    music_cents: int
    assembly_cents: int
    simulated_stages: list[str]

    @property
    def total_cents(self) -> int:
        return sum(s.total for s in self.scenes) + self.music_cents + self.assembly_cents

    @property
    def runtime_sec(self) -> float:
        return sum(s.duration_sec for s in self.scenes)

    def token(self, movie_id: str, storyboard_versions: list[str]) -> str:
        """Binds a confirmation to exactly this estimate + storyboard state."""
        blob = json.dumps({"m": movie_id, "t": self.total_cents, "sb": storyboard_versions}, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:32]

    def as_dict(self) -> dict:
        return {
            "total_cents": self.total_cents,
            "runtime_sec": round(self.runtime_sec, 1),
            "music_cents": self.music_cents,
            "assembly_cents": self.assembly_cents,
            "simulated_stages": self.simulated_stages,
            "scenes": [{**asdict(s), "total_cents": s.total} for s in self.scenes],
        }


def video_billed_seconds(duration: float) -> int:
    """Most image-to-video models bill in fixed 5s/10s clips."""
    return 5 if duration <= 5.5 else 10


def plan_segments(shot_durations: list[float], max_len: float = 10.0) -> list[list[int]]:
    """Group consecutive storyboard shots into video-generation segments of at most ``max_len`` seconds.

    Image-to-video models bill fixed 5s/10s clips, so generating one clip per short shot would waste
    money. Shots remain the composition guide inside each segment's prompt.
    """
    segs: list[list[int]] = []
    cur: list[int] = []
    total = 0.0
    for i, d in enumerate(shot_durations):
        if cur and total + d > max_len:
            segs.append(cur)
            cur, total = [], 0.0
        cur.append(i)
        total += d
    if cur:
        segs.append(cur)
    return segs or [[0]]
