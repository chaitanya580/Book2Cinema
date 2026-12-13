"""Chapter identification (deterministic, no AI).

Strategy, in order:
1. Structural boundaries from the container (EPUB spine documents, DOCX headings).
2. Textual chapter markers ("Chapter 3", "CHAPTER III", "Part Two", roman numerals, ALL-CAPS titles).
3. Fallback: split into balanced pseudo-chapters on paragraph boundaries (~CHUNK_WORDS).

Very long chapters are additionally chunked so no single model request is unbounded.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.config import get_settings
from app.services.extraction import ExtractedBook

_ROMAN = r"[IVXLCDM]{1,7}"
_NUMWORD = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|" \
           r"sixteen|seventeen|eighteen|nineteen|twenty|first|second|third|fourth|fifth|sixth|seventh|eighth|" \
           r"ninth|tenth)"
CHAPTER_RE = re.compile(
    rf"^\s*(?:(?:chapter|chap\.|book|part|act|scene)\s+(?:\d+|{_ROMAN}|{_NUMWORD})\b.*|(?:{_ROMAN}|\d{{1,3}})\.?\s*$)",
    re.IGNORECASE,
)
CAPS_TITLE_RE = re.compile(r"^[A-Z][A-Z0-9 ,'’\-:;!?]{3,70}$")


@dataclass
class Chapter:
    index: int
    title: str
    content: str

    @property
    def word_count(self) -> int:
        return len(self.content.split())


def _is_heading(par: str) -> bool:
    if len(par) > 90 or "\n" in par.strip() and len(par.split()) > 14:
        return False
    first = par.strip().split("\n")[0]
    if CHAPTER_RE.match(first):
        return True
    return bool(CAPS_TITLE_RE.match(first)) and len(first.split()) <= 10


def detect_chapters(book: ExtractedBook) -> list[Chapter]:
    s = get_settings()
    raw: list[tuple[str | None, str]] = []

    if len(book.sections) > 1 and any(sec.is_heading_boundary for sec in book.sections):
        for sec in book.sections:
            raw.extend(_split_markers(sec.text, sec.title))
    else:
        raw = _split_markers(book.full_text, None)

    # drop front matter-ish fragments that are tiny (copyright pages, TOCs)
    raw = [(t, c) for t, c in raw if len(c.split()) >= 40] or [(None, book.full_text)]

    # if no markers and the text is long, split into balanced pseudo-chapters
    if len(raw) == 1 and len(raw[0][1].split()) > s.chunk_words * 1.5:
        raw = [(None, c) for c in _balanced_split(raw[0][1], s.chunk_words)]

    chapters: list[Chapter] = []
    for title, content in raw:
        for part_i, part in enumerate(_chunk(content, s.chunk_words)):
            idx = len(chapters)
            base = title or (book.title if len(raw) == 1 and book.title else f"Part {idx + 1}")
            chapters.append(Chapter(idx, base if part_i == 0 else f"{base} (cont. {part_i + 1})", part))
    return chapters


def _split_markers(text: str, default_title: str | None) -> list[tuple[str | None, str]]:
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    out: list[tuple[str | None, list[str]]] = []
    title = default_title
    buf: list[str] = []
    for p in paras:
        if _is_heading(p):
            if buf:
                out.append((title, buf))
            elif title and out == [] and default_title is None:
                pass
            # merge "CHAPTER I" + "THE TITLE" style double headings
            if not buf and title and title != default_title and len(title) < 30 and CHAPTER_RE.match(title):
                title = f"{title}: {p.strip().splitlines()[0].title()}"
            else:
                title = _pretty(p.strip().splitlines()[0])
            buf = []
        else:
            buf.append(p.strip())
    if buf:
        out.append((title, buf))
    return [(t, "\n\n".join(b)) for t, b in out]


def _pretty(h: str) -> str:
    h = h.strip().rstrip(".")
    if h.isupper():
        h = h.title()
        h = re.sub(r"\b(Chapter|Part|Book|Act)\s+([IVXLCDMivxlcdm]+)\b", lambda m: f"{m.group(1)} {m.group(2).upper()}", h)
        h = re.sub(r"(?<=\s)(Of|The|A|An|And|In|On|To|At)\b", lambda m: m.group(1).lower(), h)
    return h


def _balanced_split(text: str, target_words: int) -> list[str]:
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    total = sum(len(p.split()) for p in paras)
    n = max(1, round(total / target_words))
    per = total / n
    parts, buf, count = [], [], 0
    for p in paras:
        buf.append(p)
        count += len(p.split())
        if count >= per and len(parts) < n - 1:
            parts.append("\n\n".join(buf))
            buf, count = [], 0
    if buf:
        parts.append("\n\n".join(buf))
    return parts


def _chunk(content: str, max_words: int) -> list[str]:
    if len(content.split()) <= max_words * 1.5:
        return [content]
    return _balanced_split(content, max_words)
