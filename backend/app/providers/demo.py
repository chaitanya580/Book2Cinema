"""DEMO providers — used only when the corresponding paid provider is not configured.

Everything produced here is marked ``is_simulated=True`` and is visibly labelled:
* images are illustrated placeholder frames drawn with Pillow, watermarked "DEMO PLACEHOLDER";
* "video" is an FFmpeg camera move (Ken Burns) over that frame — not AI video;
* voices come from the offline espeak-ng synthesizer (robotic by design), or silence;
* music and SFX are synthesized procedurally with FFmpeg filters.
None of it is presented as AI-generated.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.providers.base import MediaResult, Usage
from app.providers.media import ImageProvider, MusicProvider, SFXProvider, VideoProvider, VoiceProvider, classify_voice
from app.services import ffmpeg

FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu")]

PALETTES = {
    "night": [(8, 10, 24), (28, 30, 70), (240, 200, 120)],
    "midnight": [(6, 8, 20), (24, 22, 60), (250, 210, 130)],
    "dawn": [(40, 30, 50), (190, 110, 90), (255, 220, 170)],
    "morning": [(60, 80, 110), (200, 170, 130), (255, 236, 200)],
    "day": [(70, 110, 150), (190, 200, 210), (255, 245, 220)],
    "evening": [(30, 20, 40), (150, 70, 60), (250, 190, 120)],
    "dusk": [(25, 20, 45), (120, 60, 80), (240, 170, 120)],
}
STYLE_TINT = {
    "anime": (1.1, 1.0, 1.15), "3d_animation": (1.05, 1.05, 1.1), "illustrated_storybook": (1.12, 1.05, 0.9),
    "fantasy_cinema": (0.95, 0.9, 1.2), "realistic_drama": (0.9, 0.9, 0.9), "cinematic_live_action": (1.0, 0.97, 0.92),
}


def _font(size: int, bold: bool = False, serif: bool = False) -> ImageFont.ImageFont:
    name = ("DejaVuSerif" if serif else "DejaVuSans") + ("-Bold" if bold else "") + ".ttf"
    for d in FONT_DIRS:
        if (d / name).exists():
            return ImageFont.truetype(str(d / name), size)
    return ImageFont.load_default()


def _font_path(bold: bool = False) -> str | None:
    name = "DejaVuSans" + ("-Bold" if bold else "") + ".ttf"
    return next((str(d / name) for d in FONT_DIRS if (d / name).exists()), None)


def _seed(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)


def _palette(text: str) -> list[tuple[int, int, int]]:
    t = text.lower()
    for k, v in PALETTES.items():
        if k in t:
            return v
    keys = list(PALETTES)
    return PALETTES[keys[_seed(text) % len(keys)]]


def _demo_usage(op: str, units: float, unit_type: str) -> Usage:
    return Usage("demo", op, "demo", units, unit_type, 0, 0, is_simulated=True)


class DemoImage(ImageProvider):
    name = "demo"
    is_simulated = True

    def describe(self) -> dict:
        return {"provider": "Demo placeholder frames (Pillow)", "model": None, "simulated": True}

    def generate(self, *, prompt: str, out: Path, aspect_ratio: str, reference_images: list[Path],
                 operation: str, title: str = "", subtitle: str = "",
                 reference_labels: list[str] | None = None) -> MediaResult:
        w, h = ffmpeg.size_for(aspect_ratio)
        w, h = w * 2, h * 2  # render at 2x for smooth camera moves
        portrait = operation == "character_image"
        top, mid, glow = _palette(prompt)
        tint = next((v for k, v in STYLE_TINT.items() if k in prompt.lower().replace(" ", "_")), (1, 1, 1))
        img = Image.new("RGB", (w, h))
        px = ImageDraw.Draw(img)
        for y in range(h):  # vertical gradient sky
            f = y / h
            c = tuple(min(255, int((top[i] * (1 - f) + mid[i] * f) * tint[i])) for i in range(3))
            px.line([(0, y), (w, y)], fill=c)
        rnd = _seed(prompt)
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        # light source
        gx, gy = (rnd % 7 + 2) * w // 10, h // 4
        for r in range(int(h * 0.35), 0, -12):
            a = int(60 * (1 - r / (h * 0.35)))
            d.ellipse([gx - r, gy - r, gx + r, gy + r], fill=(*glow, a))
        # layered hills / rooftops
        for layer_i in range(3):
            base = int(h * (0.55 + 0.12 * layer_i))
            shade = tuple(int(c * (0.45 - 0.12 * layer_i)) for c in mid)
            pts = [(0, h)]
            for x in range(0, w + 80, 80):
                bump = ((rnd >> (layer_i + x // 80 % 11)) % 90) - 45
                pts.append((x, base + bump))
            pts.append((w, h))
            d.polygon(pts, fill=(*shade, 255))
        img = Image.alpha_composite(img.convert("RGBA"), layer.filter(ImageFilter.GaussianBlur(2)))
        d = ImageDraw.Draw(img)
        # figures for characters
        names = [n.strip() for n in subtitle.split(",") if n.strip()] if subtitle else []
        if portrait:
            names = names[:1] or [title]
        for i, n in enumerate(names[:4]):
            cx = int(w * (0.5 if portrait else (0.25 + 0.5 * (i + 0.5) / max(1, len(names[:4])))))
            scale = 2.2 if portrait else (0.55 if "elf" in n.lower() else 1.0)
            fh = int(h * 0.32 * scale)
            fy = int(h * (0.74 if not portrait else 0.98))
            col = tuple(40 + (_seed(n) >> s) % 160 for s in (0, 8, 16))
            d.ellipse([cx - fh // 7, fy - fh, cx + fh // 7, fy - fh + fh // 3.5], fill=col + (255,))
            d.rounded_rectangle([cx - fh // 4, fy - fh + fh // 3.6, cx + fh // 4, fy], radius=fh // 10,
                                fill=tuple(int(c * 0.7) for c in col) + (255,))
            if not portrait:
                d.text((cx, fy + 14), n, font=_font(max(18, h // 40), bold=True), fill=(255, 255, 255, 230),
                       anchor="ma")
        # letterbox title + description
        d.rectangle([0, 0, w, int(h * 0.11)], fill=(0, 0, 0, 255))
        d.rectangle([0, int(h * 0.80), w, h], fill=(0, 0, 0, 210))
        d.text((w // 30, int(h * 0.055)), (title or "Scene")[:70], font=_font(h // 22, bold=True, serif=True),
               fill=(245, 230, 200), anchor="lm")
        body = textwrap.fill(prompt.split(". Style:")[0][:260], width=int(w / (h / 36)))
        d.multiline_text((w // 30, int(h * 0.82)), body, font=_font(h // 40), fill=(220, 220, 220), spacing=6)
        # unmissable watermark
        tag = "DEMO PLACEHOLDER · NOT AI-GENERATED"
        f = _font(h // 34, bold=True)
        tw = d.textlength(tag, font=f)
        d.rounded_rectangle([w - tw - w // 20, int(h * 0.025), w - w // 40, int(h * 0.085)], radius=12,
                            fill=(200, 60, 50, 235))
        d.text((w - tw - w // 28, int(h * 0.055)), tag, font=f, fill=(255, 255, 255), anchor="lm")
        out.parent.mkdir(parents=True, exist_ok=True)
        img.convert("RGB").save(out, "PNG", optimize=True)
        return MediaResult(out, "image/png", _demo_usage(operation, 1, "images"), is_simulated=True,
                           provider=self.name, metadata={"references_used": len(reference_images)})


class DemoVideo(VideoProvider):
    name = "demo"
    is_simulated = True
    MOVES = [
        "z='min(zoom+0.0009,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
        "z='1.15':x='(iw-iw/zoom)*on/{n}':y='ih/2-(ih/zoom/2)'",
        "z='if(eq(on,0),1.2,max(zoom-0.0009,1.0))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
        "z='1.15':x='(iw-iw/zoom)*(1-on/{n})':y='(ih-ih/zoom)/3'",
    ]

    def describe(self) -> dict:
        return {"provider": "Demo camera moves over storyboard frames (FFmpeg)", "model": None, "simulated": True}

    def generate(self, *, prompt: str, start_image: Path, out: Path, duration_sec: float, aspect_ratio: str,
                 motion_hint: int = 0) -> MediaResult:
        from app.core.config import get_settings
        fps = get_settings().render_fps
        w, h = ffmpeg.size_for(aspect_ratio)
        n = max(1, int(duration_sec * fps))
        move = self.MOVES[motion_hint % len(self.MOVES)].format(n=n)
        out.parent.mkdir(parents=True, exist_ok=True)
        # Demo storyboard frames have a title band (top 11%) and a caption band (bottom 20%). Move the camera over
        # the art only, so the caption never fights the real subtitles, and stamp a fixed watermark that stays in
        # frame for the whole clip (the frame's own label would be cropped by the zoom).
        font = _font_path(bold=True)
        mark = (f",drawtext=fontfile='{font}':text='DEMO PLACEHOLDER - NOT AI-GENERATED':x=w-tw-{w // 40}:"
                f"y={h // 30}:fontsize={max(12, h // 34)}:fontcolor=white:box=1:boxcolor=0xC0392B@0.85:"
                f"boxborderw={max(4, h // 90)}") if font else ""
        vf = (f"crop=iw:ih*0.69:0:ih*0.11,scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,"
              f"crop={w * 2}:{h * 2},zoompan={move}:d={n}:s={w}x{h}:fps={fps}{mark},format=yuv420p")
        ffmpeg.run(["-loop", "1", "-i", str(start_image), "-vf", vf,
                    "-frames:v", str(n), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", str(out)])
        return MediaResult(out, "video/mp4", _demo_usage("video_clip", duration_sec, "seconds"),
                           duration_sec=duration_sec, is_simulated=True, provider=self.name)


class DemoVoice(VoiceProvider):
    name = "demo"
    is_simulated = True
    VOICES = {"male_mature": ("en-gb+m3", 40, 150), "male_young": ("en-us+m1", 55, 160),
              "female_mature": ("en-gb+f3", 60, 150), "female_young": ("en-us+f4", 70, 160),
              "child": ("en-us+f2", 95, 175), "narrator": ("en-gb+m7", 38, 145)}

    def __init__(self) -> None:
        self.engine = shutil.which("espeak-ng") or shutil.which("espeak")

    def describe(self) -> dict:
        return {"provider": "Demo offline TTS (espeak-ng)" if self.engine else "Demo silent voice track",
                "model": None, "simulated": True}

    def pick_voice(self, name: str, description: str) -> str:
        return classify_voice(f"{name} {description}")

    def list_voices(self) -> list[dict]:
        return [{"id": k, "name": k.replace("_", " ").title(), "description": "Offline demo voice (espeak-ng)"}
                for k in self.VOICES]

    def synthesize(self, *, text: str, voice: str, out: Path, operation: str = "voice") -> MediaResult:
        out = out.with_suffix(".wav")
        out.parent.mkdir(parents=True, exist_ok=True)
        v, pitch, speed = self.VOICES.get(voice, self.VOICES["narrator"])
        if self.engine:
            subprocess.run([self.engine, "-v", v, "-p", str(pitch), "-s", str(speed), "-w", str(out), "--", text],
                           check=True, capture_output=True, timeout=120)
        else:  # silence sized to reading speed
            secs = max(1.5, len(text.split()) / 2.6)
            ffmpeg.run(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{secs:.2f}", str(out)])
        return MediaResult(out, "audio/wav", _demo_usage(operation, len(text), "characters"),
                           duration_sec=ffmpeg.duration(out), is_simulated=True, provider=self.name)


class DemoMusic(MusicProvider):
    name = "demo"
    is_simulated = True

    def describe(self) -> dict:
        return {"provider": "Demo procedural score (FFmpeg synthesis)", "model": None, "simulated": True}

    def compose(self, *, prompt: str, seconds: float, out: Path) -> MediaResult:
        out = out.with_suffix(".wav")
        out.parent.mkdir(parents=True, exist_ok=True)
        minor = any(w in prompt.lower() for w in ("dark", "sad", "tense", "mystery", "melanch"))
        third = 1.1892 if minor else 1.2599
        # slow 4-chord progression (I-vi-IV-V or i-VI-III-VII), 6s per chord, soft pad with tremolo
        roots = "if(lt(mod(t,24),6),174.61,if(lt(mod(t,24),12),146.83,if(lt(mod(t,24),18),116.54,130.81)))"
        expr = (f"0.05*(sin(2*PI*{roots}*t)+0.7*sin(2*PI*{roots}*{third}*t)+0.6*sin(2*PI*{roots}*1.4983*t)"
                f"+0.3*sin(2*PI*{roots}*2*t))*(0.75+0.25*sin(2*PI*0.2*t))")
        fade_out = max(0.0, seconds - 4)
        ffmpeg.run(["-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d={seconds:.2f}",
                    "-af", f"lowpass=f=1800,aecho=0.8:0.7:60|120:0.25|0.15,afade=t=in:d=3,"
                           f"afade=t=out:st={fade_out:.2f}:d=4",
                    "-ac", "2", str(out)])
        return MediaResult(out, "audio/wav", _demo_usage("music", seconds, "seconds"), duration_sec=seconds,
                           is_simulated=True, provider=self.name)


class DemoSFX(SFXProvider):
    name = "demo"
    is_simulated = True

    def describe(self) -> dict:
        return {"provider": "Demo procedural ambience (FFmpeg synthesis)", "model": None, "simulated": True}

    def generate(self, *, prompt: str, seconds: float, out: Path) -> MediaResult:
        out = out.with_suffix(".wav")
        out.parent.mkdir(parents=True, exist_ok=True)
        p = prompt.lower()
        layers = ["anoisesrc=color=brown:amplitude=0.04:r=44100"]
        if any(k in p for k in ("clock", "tick", "midnight", "strikes")):
            layers.append("aevalsrc='0.25*sin(2*PI*1800*t)*lt(mod(t,1),0.015)':s=44100")
        if any(k in p for k in ("hammer", "tap", "stitch", "workshop")):
            layers.append("aevalsrc='0.18*sin(2*PI*900*t)*lt(mod(t,0.37),0.02)':s=44100")
        if any(k in p for k in ("wind", "storm", "night air")):
            layers.append("anoisesrc=color=pink:amplitude=0.03:r=44100")
        inputs = []
        for layer in layers:
            inputs += ["-f", "lavfi", "-t", f"{seconds:.2f}", "-i", layer]
        mix = f"amix=inputs={len(layers)}:normalize=0," if len(layers) > 1 else ""
        ffmpeg.run([*inputs, "-filter_complex", f"{mix}lowpass=f=3000,afade=t=in:d=0.5,"
                    f"afade=t=out:st={max(0.0, seconds - 0.8):.2f}:d=0.8", "-ac", "2", str(out)])
        return MediaResult(out, "audio/wav", _demo_usage("sfx", seconds, "seconds"), duration_sec=seconds,
                           is_simulated=True, provider=self.name)
