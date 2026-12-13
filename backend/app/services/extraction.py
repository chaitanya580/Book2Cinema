"""Book file validation and real text extraction (PDF / EPUB / DOCX / TXT).

Validation is done on content, not on the filename: magic bytes, ZIP structure for EPUB/DOCX,
decompression-bomb guards, page/word limits. Extraction returns ordered *sections* (EPUB spine
items / DOCX heading blocks / PDF pages) which the chapter detector turns into chapters.
"""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser

from app.core.config import get_settings

ALLOWED_EXTENSIONS = {"pdf", "epub", "docx", "txt"}
MAX_ZIP_UNCOMPRESSED = 300 * 1024 * 1024
MAX_ZIP_ENTRIES = 5000


class ExtractionError(Exception):
    """User-facing: the file is unsupported, malformed, empty or too large."""


@dataclass
class Section:
    title: str | None
    text: str
    is_heading_boundary: bool = False


@dataclass
class ExtractedBook:
    file_format: str
    sections: list[Section]
    title: str | None = None
    author: str | None = None
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n\n".join(s.text for s in self.sections)

    @property
    def word_count(self) -> int:
        return len(self.full_text.split())


# --------------------------------------------------------------------------- validation
def sanitize_filename(name: str) -> str:
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip(" .")
    return (name or "book")[:120]


def detect_format(filename: str, data: bytes) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ExtractionError("Unsupported file type. Upload a PDF, EPUB or DOCX file.")
    if not data:
        raise ExtractionError("The file is empty.")
    if ext == "pdf":
        if not data[:1024].lstrip().startswith(b"%PDF-"):
            raise ExtractionError("This file is not a valid PDF.")
        return "pdf"
    if ext in ("epub", "docx"):
        if not data.startswith(b"PK\x03\x04"):
            raise ExtractionError(f"This file is not a valid {ext.upper()} (not a ZIP container).")
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as e:
            raise ExtractionError(f"This {ext.upper()} file is corrupted.") from e
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_ZIP_UNCOMPRESSED:
            raise ExtractionError("The file expands to an unreasonable size and was rejected.")
        names = set(zf.namelist())
        if ext == "epub":
            mt = zf.read("mimetype").decode(errors="ignore").strip() if "mimetype" in names else ""
            if mt != "application/epub+zip" and "META-INF/container.xml" not in names:
                raise ExtractionError("This file is not a valid EPUB.")
        if ext == "docx" and "word/document.xml" not in names:
            raise ExtractionError("This file is not a valid DOCX document.")
        return ext
    # txt (used by the bundled demo and API clients)
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ExtractionError("Text files must be UTF-8.") from e
    if b"\x00" in data[:4096]:
        raise ExtractionError("This does not look like a text file.")
    return "txt"


# --------------------------------------------------------------------------- normalisation
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("­", "").replace("﻿", "")
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    text = re.sub(r"[ \t ]+", " ", text)
    # join hard-wrapped lines inside paragraphs; keep blank-line paragraph breaks
    paras = re.split(r"\n\s*\n", text)
    out = []
    for p in paras:
        lines = [ln.strip() for ln in p.split("\n") if ln.strip()]
        if not lines:
            continue
        out.append(" ".join(lines) if not _looks_like_heading_block(lines) else "\n".join(lines))
    return "\n\n".join(out).strip()


def _looks_like_heading_block(lines: list[str]) -> bool:
    return len(lines) <= 2 and all(len(ln) < 70 for ln in lines) and not lines[-1].endswith((".", ",", ";"))


# --------------------------------------------------------------------------- extractors
def _extract_pdf(data: bytes) -> ExtractedBook:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    s = get_settings()
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as e:  # noqa: BLE001
                raise ExtractionError("This PDF is password-protected.") from e
        n = len(reader.pages)
    except PdfReadError as e:
        raise ExtractionError("This PDF is corrupted or unreadable.") from e
    if n > s.max_pdf_pages:
        raise ExtractionError(f"PDF has {n} pages; the limit is {s.max_pdf_pages}.")
    sections: list[Section] = []
    for page in reader.pages:
        try:
            raw = page.extract_text() or ""
        except Exception:  # noqa: BLE001
            raw = ""
        txt = clean_text(pdf_paragraphs(raw))
        if txt:
            sections.append(Section(None, txt))
    meta = reader.metadata or {}
    book = ExtractedBook("pdf", _merge_pages(sections), title=_meta(meta, "/Title"), author=_meta(meta, "/Author"),
                         page_count=n)
    if not book.sections:
        raise ExtractionError("No selectable text was found in this PDF. Scanned (image-only) PDFs need OCR, "
                              "which is not supported yet.")
    return book


_PDF_HEADING = re.compile(r"^\s*((chapter|part|book|act)\s+([0-9]+|[ivxlcdm]+|[a-z]+)\b.*|[IVXLCDM]{1,6}\.?)\s*$",
                          re.IGNORECASE)


def pdf_paragraphs(raw: str) -> str:
    """PDF text has hard line breaks but rarely blank lines: rebuild paragraph and heading breaks."""
    lines = [ln.rstrip() for ln in raw.replace("\r", "").split("\n")]
    lengths = sorted(len(ln) for ln in lines if len(ln) > 20)
    typical = lengths[int(len(lengths) * 0.75)] if lengths else 80
    out: list[str] = []
    for i, ln in enumerate(lines):
        stripped = ln.strip()
        if not stripped:
            out.append("")
            continue
        is_heading = bool(_PDF_HEADING.match(stripped)) or (
            stripped.isupper() and len(stripped.split()) <= 10 and len(stripped) > 3)
        if is_heading:
            out += ["", stripped, ""]
            continue
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if _BYLINE.match(stripped) or (len(stripped) < typical * 0.6 and not re.search(r"[.!?,;:\"”’)]$", stripped)
                                       and nxt[:1].isupper() and len(stripped.split()) <= 10):
            out += ["", stripped, ""]  # a short unpunctuated line is a title, heading or byline
            continue
        out.append(stripped)
        ends_sentence = re.search(r"[.!?:\"”’)]$", stripped)
        if ends_sentence and len(stripped) < typical * 0.85 and i + 1 < len(lines):
            out.append("")
    return "\n".join(out)


_BYLINE = re.compile(r"^\s*by\s+([A-Z][\w.'’\- ]{1,60}?)\s*(?:\(.*\))?\s*$", re.IGNORECASE)


def split_front_matter(book: ExtractedBook) -> None:
    """Moves a leading title line and "By <author>" byline out of the story text into metadata, so they
    are not mistaken for the first sentence of the story (summaries, loglines, scene one)."""
    if not book.sections:
        return
    first = book.sections[0]
    paras = [p for p in re.split(r"\n\s*\n", first.text) if p.strip()]
    if len(paras) < 2:
        return
    title = author = None
    i = 0
    head = paras[0].strip()
    if (len(head.split()) <= 10 and "\n" not in head and not re.search(r"[.!?,;:\"”]$", head)
            and not re.match(r"^(chapter|part|book|act)\b", head, re.IGNORECASE)):
        title, i = head, 1
    if i < len(paras) and (m := _BYLINE.match(paras[i].strip())):
        author, i = m.group(1).strip(), i + 1
    if title and author is None and book.title and book.title.lower() != title.lower():
        return  # an unrelated short first line (e.g. an epigraph) — leave the text alone
    if title is None and author is None:
        return
    if title and head.isupper() and author is None:
        return  # ALL-CAPS headings are chapter titles; chapter detection handles them
    book.title = book.title or (title.title() if title and title.isupper() else title)
    book.author = book.author or author
    book.sections[0] = Section(first.title, "\n\n".join(p.strip() for p in paras[i:]), first.is_heading_boundary)


def _merge_pages(pages: list[Section]) -> list[Section]:
    """Rejoin sentences split across page breaks; drop repeated running headers/page numbers."""
    merged: list[Section] = []
    for sec in pages:
        text = re.sub(r"^\s*\d{1,4}\s*$", "", sec.text, flags=re.M).strip()
        if not text:
            continue
        if merged and not re.search(r"[.!?\"'”’)]\s*$", merged[-1].text) and text[:1].islower():
            merged[-1] = Section(None, merged[-1].text + " " + text)
        else:
            merged.append(Section(None, text))
    return merged


def _meta(meta, key: str) -> str | None:  # noqa: ANN001
    try:
        v = meta.get(key)
        v = str(v).strip() if v else None
        return v if v and v.lower() not in ("untitled", "unknown") else None
    except Exception:  # noqa: BLE001
        return None


class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "blockquote", "tr"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.headings: list[str] = []
        self._in_heading = False
        self._skip = 0
        self._cur_heading: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        if tag in ("script", "style", "head"):
            self._skip += 1
        if tag in ("h1", "h2", "h3"):
            self._in_heading = True
            self._cur_heading = []
        if tag in self.BLOCK:
            self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head"):
            self._skip = max(0, self._skip - 1)
        if tag in ("h1", "h2", "h3") and self._in_heading:
            self._in_heading = False
            h = " ".join("".join(self._cur_heading).split())
            if h:
                self.headings.append(h)
        if tag in self.BLOCK:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        self.parts.append(data)
        if self._in_heading:
            self._cur_heading.append(data)


def _extract_epub(data: bytes) -> ExtractedBook:
    import ebooklib
    from ebooklib import epub

    try:
        book = epub.read_epub(io.BytesIO(data), options={"ignore_ncx": True})
    except Exception as e:  # noqa: BLE001
        raise ExtractionError("This EPUB is corrupted or unreadable.") from e
    sections: list[Section] = []
    for idref, _linear in book.spine:
        item = book.get_item_with_id(idref)
        if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        p = _HTMLText()
        try:
            p.feed(item.get_content().decode("utf-8", errors="replace"))
        except Exception:  # noqa: BLE001
            continue
        text = clean_text("".join(p.parts))
        if text and len(text.split()) > 15:
            sections.append(Section(p.headings[0] if p.headings else None, text, is_heading_boundary=True))

    def dc(name: str) -> str | None:
        try:
            v = book.get_metadata("DC", name)
            return str(v[0][0]).strip() if v else None
        except Exception:  # noqa: BLE001
            return None

    if not sections:
        raise ExtractionError("No readable text was found in this EPUB.")
    return ExtractedBook("epub", sections, title=dc("title"), author=dc("creator"))


def _extract_docx(data: bytes) -> ExtractedBook:
    import docx

    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise ExtractionError("This DOCX file is corrupted or unreadable.") from e
    sections: list[Section] = []
    cur_title: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if buf:
            sections.append(Section(cur_title, clean_text("\n\n".join(buf)), is_heading_boundary=cur_title is not None))

    for para in d.paragraphs:
        txt = para.text.strip()
        if not txt:
            continue
        style = (para.style.name or "").lower() if para.style is not None else ""
        if style.startswith("heading") or style == "title":
            if style == "title" and not sections and not buf:
                cur_title = None
                sections.append(Section("__TITLE__", txt))
                continue
            flush()
            buf, cur_title = [], txt
        else:
            buf.append(txt)
    flush()
    title = None
    if sections and sections[0].title == "__TITLE__":
        title = sections.pop(0).text
    props = d.core_properties
    if not sections:
        raise ExtractionError("No readable text was found in this DOCX.")
    return ExtractedBook("docx", sections, title=title or (props.title or None), author=props.author or None)


def _extract_txt(data: bytes) -> ExtractedBook:
    text = clean_text(data.decode("utf-8"))
    if not text:
        raise ExtractionError("The text file is empty.")
    return ExtractedBook("txt", [Section(None, text)])


def extract_book(filename: str, data: bytes) -> ExtractedBook:
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise ExtractionError(f"File is larger than {s.max_upload_mb} MB.")
    fmt = detect_format(filename, data)
    book = {"pdf": _extract_pdf, "epub": _extract_epub, "docx": _extract_docx, "txt": _extract_txt}[fmt](data)
    split_front_matter(book)
    wc = book.word_count
    if wc < 150:
        raise ExtractionError(f"Only {wc} words of story text were found; at least 150 are needed to adapt a story.")
    if wc > s.max_book_words:
        raise ExtractionError(f"The book has {wc:,} words; the current limit is {s.max_book_words:,}.")
    return book
