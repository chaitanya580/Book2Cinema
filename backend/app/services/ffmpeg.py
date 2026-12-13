"""Thin, safe wrappers around ffmpeg/ffprobe (argument lists, never a shell)."""
from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import log

logger = logging.getLogger("b2c.ffmpeg")

ASPECT_SIZES = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (960, 960), "2.39:1": (1280, 536),
                "4:3": (960, 720)}


class FFmpegError(Exception):
    pass


def size_for(aspect: str) -> tuple[int, int]:
    return ASPECT_SIZES.get(aspect, ASPECT_SIZES["16:9"])


def run(args: list[str], timeout: int = 900) -> None:
    s = get_settings()
    cmd = [s.ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", *args]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as e:
        raise FFmpegError("ffmpeg timed out") from e
    except FileNotFoundError as e:
        raise FFmpegError("ffmpeg is not installed") from e
    if p.returncode != 0:
        log(logger, logging.ERROR, "ffmpeg failed", code=p.returncode, stderr=p.stderr[-800:])
        raise FFmpegError(f"ffmpeg failed: {p.stderr.strip()[-400:]}")


def probe(path: Path) -> dict:
    s = get_settings()
    try:
        p = subprocess.run([s.ffprobe_bin, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                            str(path)], capture_output=True, text=True, timeout=120, check=False)
    except FileNotFoundError as e:
        raise FFmpegError("ffprobe is not installed") from e
    if p.returncode != 0:
        raise FFmpegError(f"ffprobe could not read {path.name}: {p.stderr.strip()[-300:]}")
    return json.loads(p.stdout or "{}")


def duration(path: Path) -> float:
    info = probe(path)
    try:
        return float(info["format"]["duration"])
    except (KeyError, ValueError):
        streams = [float(s["duration"]) for s in info.get("streams", []) if s.get("duration")]
        if not streams:
            raise FFmpegError(f"unknown duration for {path.name}") from None
        return max(streams)


def has_stream(info: dict, kind: str) -> bool:
    return any(s.get("codec_type") == kind for s in info.get("streams", []))


def available() -> bool:
    try:
        run(["-version"], timeout=20)
        return True
    except FFmpegError:
        return False
