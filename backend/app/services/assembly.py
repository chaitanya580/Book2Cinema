"""Movie assembly with FFmpeg.

Input: per-scene shot clips, voice lines, an SFX bed, one music bed.
Output: a verified H.264/AAC MP4 with burned-in (optional) and side-car (SRT/VTT) subtitles,
title and end cards, crossfade transitions and music ducked under dialogue.

Each scene is first rendered to an intermediate with identical codec parameters, so the final
crossfade chain is predictable and its timings (used for subtitles) are exact.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

from app.core.config import get_settings
from app.core.logging import log
from app.providers.demo import _font
from app.services import ffmpeg
from app.services.subtitles import Cue, cues_from_words, write_srt, write_vtt

logger = logging.getLogger("b2c.assembly")
FADE = 0.6
LEAD_IN = 0.6
GAP = 0.35
TAIL = 0.9


class AssemblyError(Exception):
    pass


@dataclass
class VoiceLine:
    path: Path
    text: str
    speaker: str
    duration: float = 0.0
    words: list | None = None  # [[word, start, end]] from the voice provider, when it returns timings
    start: float = 0.0


@dataclass
class SceneInput:
    number: int
    title: str
    clips: list[Path]
    voices: list[VoiceLine]
    sfx: Path | None
    planned_duration: float
    duration: float = 0.0
    cues: list[Cue] = field(default_factory=list)


@dataclass
class AssemblyResult:
    video: Path
    srt: Path
    vtt: Path
    poster: Path
    thumbnail: Path
    duration: float
    width: int
    height: int
    size_bytes: int
    sha256: str
    probe: dict


def _card(path: Path, w: int, h: int, lines: list[tuple[str, int, tuple[int, int, int], bool]]) -> Path:
    img = Image.new("RGB", (w, h), (6, 6, 9))
    d = ImageDraw.Draw(img)
    total = sum(sz + 18 for _, sz, _, _ in lines)
    y = (h - total) // 2
    for text, sz, color, serif in lines:
        d.text((w // 2, y), text, font=_font(sz, bold=serif, serif=serif), fill=color, anchor="ma")
        y += sz + 18
    img.save(path)
    return path


def _still_clip(image: Path, seconds: float, out: Path, w: int, h: int, fps: int) -> Path:
    ffmpeg.run(["-loop", "1", "-i", str(image), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-vf", f"scale={w}:{h},fps={fps},format=yuv420p,fade=t=in:d=0.8,fade=t=out:st={seconds - 0.8:.2f}:d=0.8",
                "-t", f"{seconds:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-c:a", "aac", "-b:a", "160k", "-shortest", str(out)])
    return out


def _render_scene(sc: SceneInput, work: Path, w: int, h: int, fps: int) -> Path:
    if not sc.clips:
        raise AssemblyError(f"Scene {sc.number} has no video clips")
    for c in sc.clips:
        if not c.exists() or c.stat().st_size == 0:
            raise AssemblyError(f"Scene {sc.number}: missing clip {c.name}")
    # timing: lay voices out sequentially
    t = LEAD_IN
    for v in sc.voices:
        v.duration = ffmpeg.duration(v.path)
        v.start = t
        if v.words:  # real word timings → cues cut where the words are actually spoken
            sc.cues += cues_from_words(v.words, t, v.speaker)
        else:
            sc.cues.append(Cue(t, t + v.duration, v.text, v.speaker))
        t += v.duration + GAP
    voice_end = (t - GAP + TAIL) if sc.voices else 0
    sc.duration = round(max(sc.planned_duration, voice_end, 3.0), 2)

    # video: normalize + concat shot clips, hold last frame, trim to scene duration
    args: list[str] = []
    for c in sc.clips:
        args += ["-i", str(c)]
    norm = "".join(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},"
                   f"setsar=1,format=yuv420p[v{i}];" for i in range(len(sc.clips)))
    cat = "".join(f"[v{i}]" for i in range(len(sc.clips))) + f"concat=n={len(sc.clips)}:v=1:a=0[cat];"
    vf = f"{norm}{cat}[cat]tpad=stop_mode=clone:stop_duration={sc.duration:.2f},trim=duration={sc.duration:.2f}," \
         f"setpts=PTS-STARTPTS[vout]"
    # audio: voices delayed into place + SFX bed
    n_in = len(sc.clips)
    a_parts, a_labels = [], []
    for i, v in enumerate(sc.voices):
        args += ["-i", str(v.path)]
        delay = int(v.start * 1000)
        a_parts.append(f"[{n_in}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={delay}|{delay},"
                       f"volume=1.6[va{i}]")
        a_labels.append(f"[va{i}]")
        n_in += 1
    if sc.sfx and sc.sfx.exists():
        args += ["-stream_loop", "-1", "-i", str(sc.sfx)]
        a_parts.append(f"[{n_in}:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.45,"
                       f"atrim=duration={sc.duration:.2f}[sfx]")
        a_labels.append("[sfx]")
        n_in += 1
    args += ["-f", "lavfi", "-t", f"{sc.duration:.2f}", "-i", "anullsrc=r=48000:cl=stereo"]
    a_labels.append(f"[{n_in}:a]")
    af = ";".join(a_parts + [f"{''.join(a_labels)}amix=inputs={len(a_labels)}:duration=longest:normalize=0,"
                             f"apad,atrim=duration={sc.duration:.2f}[aout]"])
    out = work / f"scene_{sc.number:03d}.mp4"
    ffmpeg.run([*args, "-filter_complex", f"{vf};{af}", "-map", "[vout]", "-map", "[aout]", "-r", str(fps),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", f"{sc.duration:.2f}", str(out)])
    return out


def assemble(*, scenes: list[SceneInput], music: Path | None, work: Path, title: str, book_title: str,
             author: str, aspect_ratio: str, simulated_notes: list[str], burn_subtitles: bool,
             credits_lines: list[str]) -> AssemblyResult:
    s = get_settings()
    w, h = ffmpeg.size_for(aspect_ratio)
    fps = s.render_fps
    work.mkdir(parents=True, exist_ok=True)
    if not scenes:
        raise AssemblyError("No scenes to assemble")

    # 1. title + end cards
    title_png = _card(work / "title.png", w, h, [("BOOK2CINEMA PRESENTS", max(16, h // 40), (160, 150, 130), False),
                                                  (title, max(28, h // 14), (245, 230, 200), True),
                                                  (f"Based on “{book_title}”" + (f" by {author}" if author and
                                                   author != "Unknown" else ""), max(16, h // 36),
                                                   (190, 190, 190), False)])
    end_lines = [("THE END", max(28, h // 14), (245, 230, 200), True)]
    for note in simulated_notes:
        end_lines.append((note, max(14, h // 48), (230, 120, 100), False))
    for line in credits_lines:
        end_lines.append((line, max(14, h // 48), (170, 170, 170), False))
    end_png = _card(work / "end.png", w, h, end_lines)
    segments = [_still_clip(title_png, 4.0, work / "title.mp4", w, h, fps)]
    durations = [4.0]

    # 2. scenes
    for sc in scenes:
        log(logger, logging.INFO, "rendering scene", scene=sc.number, clips=len(sc.clips), voices=len(sc.voices))
        segments.append(_render_scene(sc, work, w, h, fps))
        durations.append(sc.duration)
    segments.append(_still_clip(end_png, 6.0, work / "end.mp4", w, h, fps))
    durations.append(6.0)

    # 3. crossfade chain + exact subtitle offsets
    offsets = [0.0]
    for d in durations[:-1]:
        offsets.append(offsets[-1] + d - FADE)
    total = offsets[-1] + durations[-1]
    cues: list[Cue] = []
    for i, sc in enumerate(scenes, start=1):
        cues += [Cue(c.start + offsets[i], c.end + offsets[i], c.text, c.speaker) for c in sc.cues]
    srt, vtt = write_srt(cues, work / "subtitles.srt"), write_vtt(cues, work / "subtitles.vtt")

    args: list[str] = []
    for seg in segments:
        args += ["-i", str(seg)]
    vchain, achain = [], []
    prev_v, prev_a = "[0:v]", "[0:a]"
    for i in range(1, len(segments)):
        off = offsets[i]
        vchain.append(f"{prev_v}[{i}:v]xfade=transition=fade:duration={FADE}:offset={off:.3f}[xv{i}]")
        achain.append(f"{prev_a}[{i}:a]acrossfade=d={FADE}[xa{i}]")
        prev_v, prev_a = f"[xv{i}]", f"[xa{i}]"
    music_idx = len(segments)
    filters = vchain + achain
    if burn_subtitles and cues:
        style = "FontName=DejaVu Sans,FontSize=18,PrimaryColour=&H00F0F0F0,OutlineColour=&H80000000,BorderStyle=1," \
                "Outline=1.4,Shadow=0,MarginV=28"
        srt_esc = str(srt).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
        filters.append(f"{prev_v}subtitles=filename='{srt_esc}':force_style='{style}'[vfinal]")
        prev_v = "[vfinal]"
    if music and music.exists():
        args += ["-stream_loop", "-1", "-i", str(music)]
        filters.append(f"[{music_idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.32,"
                       f"atrim=duration={total:.2f},afade=t=in:d=2,afade=t=out:st={max(0, total - 4):.2f}:d=4[mus]")
        filters.append(f"{prev_a}asplit=2[dlg][sc]")
        filters.append("[mus][sc]sidechaincompress=threshold=0.04:ratio=6:attack=20:release=400[duck]")
        filters.append("[dlg][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[afinal]")
        prev_a = "[afinal]"
    final = work / "movie.mp4"
    ffmpeg.run([*args, "-filter_complex", ";".join(filters), "-map", prev_v, "-map", prev_a,
                "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-profile:v", "high",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-metadata", f"title={title}",
                "-metadata", "comment=Produced with Book2Cinema", str(final)], timeout=3600)

    # 4. poster + thumbnail from the first scene's midpoint
    first_mid = offsets[1] + durations[1] / 2 if len(durations) > 2 else total / 2
    thumb = work / "thumbnail.jpg"
    ffmpeg.run(["-ss", f"{first_mid:.2f}", "-i", str(final), "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "3",
                str(thumb)])
    poster = work / "poster.jpg"
    frame = work / "poster_frame.png"
    ffmpeg.run(["-ss", f"{first_mid:.2f}", "-i", str(final), "-frames:v", "1", str(frame)])
    _make_poster(frame, poster, title, book_title)

    # 5. verification — never mark complete without a decodable, correct file
    info = verify(final, expected_duration=total, width=w, height=h)
    return AssemblyResult(final, srt, vtt, poster, thumb, float(info["format"]["duration"]), w, h,
                          final.stat().st_size, _sha256(final), info)


def poster_from_art(art: Path, poster: Path, thumbnail: Path, title: str, book_title: str) -> None:
    """Poster (800x1200, title added here, never by the image model) and 16:9 thumbnail from AI key art."""
    _make_poster(art, poster, title, book_title)
    img = Image.open(art).convert("RGB")
    tw, th = 640, 360
    scale = max(tw / img.width, th / img.height)
    img = img.resize((max(tw, int(img.width * scale)), max(th, int(img.height * scale))))
    left = (img.width - tw) // 2
    top = max(0, min(img.height - th, int(img.height * 0.22) - th // 2))  # faces sit in the upper third
    img.crop((left, top, left + tw, top + th)).save(thumbnail, "JPEG", quality=85)


def _make_poster(frame: Path, out: Path, title: str, book_title: str) -> None:
    img = Image.open(frame).convert("RGB")
    pw, ph = 800, 1200
    scale = ph / img.height
    img = img.resize((int(img.width * scale), ph))
    left = max(0, (img.width - pw) // 2)
    img = img.crop((left, 0, left + pw, ph))
    overlay = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for y in range(ph // 2, ph):
        d.line([(0, y), (pw, y)], fill=(0, 0, 0, int(230 * (y - ph // 2) / (ph // 2))))
    img = Image.alpha_composite(img.convert("RGBA"), overlay)
    d = ImageDraw.Draw(img)
    d.text((pw // 2, int(ph * 0.80)), title[:40], font=_font(56, bold=True, serif=True), fill=(245, 230, 200),
           anchor="mm")
    d.text((pw // 2, int(ph * 0.87)), f"based on {book_title}"[:60], font=_font(26), fill=(200, 200, 200),
           anchor="mm")
    img.convert("RGB").save(out, "JPEG", quality=88)


def verify(path: Path, *, expected_duration: float, width: int, height: int) -> dict:
    if not path.exists() or path.stat().st_size < 10_000:
        raise AssemblyError("Final render is missing or empty")
    info = ffmpeg.probe(path)
    if not ffmpeg.has_stream(info, "video") or not ffmpeg.has_stream(info, "audio"):
        raise AssemblyError("Final render is missing a video or audio stream")
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    if v.get("codec_name") != "h264" or int(v["width"]) != width or int(v["height"]) != height:
        raise AssemblyError(f"Unexpected video stream: {v.get('codec_name')} {v.get('width')}x{v.get('height')}")
    dur = float(info["format"]["duration"])
    if abs(dur - expected_duration) > max(2.0, expected_duration * 0.03):
        raise AssemblyError(f"Duration {dur:.1f}s does not match expected {expected_duration:.1f}s")
    ffmpeg.run(["-v", "error", "-i", str(path), "-f", "null", "-"], timeout=1800)  # full decode test
    return info


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
