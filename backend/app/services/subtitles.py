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


def cues_from_words(words: list[list], offset: float, speaker: str, max_chars: int = 84) -> list[Cue]:
    """Subtitle cues cut at real word boundaries from per-word timings ([word, start, end] in seconds,
    relative to the start of the voice clip). Each cue ends when its last word ends."""
    out: list[Cue] = []
    cur: list[list] = []
    for w in words:
        if cur and len(" ".join(x[0] for x in cur + [w])) > max_chars:
            out.append(Cue(offset + cur[0][1], offset + cur[-1][2], " ".join(x[0] for x in cur), speaker))
            cur = []
        cur.append(w)
    if cur:
        out.append(Cue(offset + cur[0][1], offset + cur[-1][2], " ".join(x[0] for x in cur), speaker))
    return out


def words_from_alignment(characters: list[str], starts: list[float], ends: list[float]) -> list[list]:
    """ElevenLabs character alignment → [[word, start, end], ...]."""
    words: list[list] = []
    cur, s0, e0 = "", 0.0, 0.0
    for ch, s, e in zip(characters, starts, ends, strict=False):
        if ch.isspace():
            if cur:
                words.append([cur, round(s0, 3), round(e0, 3)])
            cur = ""
            continue
        if not cur:
            s0 = s
        cur += ch
        e0 = e
    if cur:
        words.append([cur, round(s0, 3), round(e0, 3)])
    return words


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
