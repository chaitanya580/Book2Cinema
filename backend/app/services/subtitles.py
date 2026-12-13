"""SRT / WebVTT generation from exact voice-line timings."""
from __future__ import annotations

import textwrap
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Cue:
    start: float
    end: float
    text: str
    speaker: str = ""


def _ts(t: float, sep: str) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def split_cues(cues: list[Cue], max_chars: int = 84) -> list[Cue]:
    """Long lines are split into consecutive cues proportional to their length."""
    out: list[Cue] = []
    for c in cues:
        chunks = textwrap.wrap(c.text, max_chars) or [c.text]
        if len(chunks) == 1:
            out.append(c)
            continue
        total = sum(len(x) for x in chunks)
        t = c.start
        for ch in chunks:
            d = (c.end - c.start) * len(ch) / total
            out.append(Cue(t, t + d, ch, c.speaker))
            t += d
    return out


def _label(c: Cue) -> str:
    text = "\n".join(textwrap.wrap(c.text, 42))
    return f"{c.speaker.upper()}: {text}" if c.speaker and c.speaker.lower() != "narrator" else text


def write_srt(cues: list[Cue], path: Path) -> Path:
    lines = []
    for i, c in enumerate(split_cues(cues), 1):
        lines += [str(i), f"{_ts(c.start, ',')} --> {_ts(c.end, ',')}", _label(c), ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_vtt(cues: list[Cue], path: Path) -> Path:
    lines = ["WEBVTT", ""]
    for c in split_cues(cues):
        lines += [f"{_ts(c.start, '.')} --> {_ts(c.end, '.')}", _label(c), ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
