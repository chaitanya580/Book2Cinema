"""Builds sample PDF / EPUB / DOCX files from the bundled public-domain story.

Used by the test-suite and handy for trying uploads by hand:
    python scripts/make_sample_books.py ../samples
"""
from __future__ import annotations

import sys
from pathlib import Path

STORY = Path(__file__).resolve().parents[1] / "app" / "demo_assets" / "elves_and_the_shoemaker.txt"


def story_parts() -> tuple[str, str, list[str]]:
    lines = STORY.read_text(encoding="utf-8").split("\n\n")
    title, credit = lines[0].split("\n", 1)
    paras = [" ".join(p.split()) for p in lines[1:] if p.strip()]
    return title.strip(), credit.strip(), paras


def chapters(paras: list[str]) -> list[tuple[str, list[str]]]:
    # split the tale into three chapters at natural turns
    return [("Chapter I: The Last Piece of Leather", paras[:5]),
            ("Chapter II: Behind the Curtain", paras[5:8]),
            ("Chapter III: The Gift", paras[8:])]


def make_pdf(out: Path) -> Path:
    from fpdf import FPDF
    title, credit, paras = story_parts()
    pdf = FPDF()
    pdf.set_title(title)
    pdf.set_author("Brothers Grimm")
    pdf.add_page()
    pdf.set_font("Times", "B", 22)
    pdf.multi_cell(0, 12, title, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Times", "I", 11)
    pdf.multi_cell(0, 8, credit.encode("latin-1", "replace").decode("latin-1"), align="C", new_x="LMARGIN", new_y="NEXT")
    for head, body in chapters(paras):
        pdf.ln(6)
        pdf.set_font("Times", "B", 15)
        pdf.multi_cell(0, 9, head.upper(), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Times", "", 12)
        for p in body:
            pdf.multi_cell(0, 6.5, p.encode("latin-1", "replace").decode("latin-1"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
    pdf.output(str(out))
    return out


def make_docx(out: Path) -> Path:
    import docx
    title, credit, paras = story_parts()
    d = docx.Document()
    d.core_properties.title, d.core_properties.author = title, "Brothers Grimm"
    d.add_heading(title, level=0)
    d.add_paragraph(credit)
    for head, body in chapters(paras):
        d.add_heading(head, level=1)
        for p in body:
            d.add_paragraph(p)
    d.save(str(out))
    return out


def make_epub(out: Path) -> Path:
    from ebooklib import epub
    title, credit, paras = story_parts()
    book = epub.EpubBook()
    book.set_identifier("b2c-sample-elves")
    book.set_title(title)
    book.set_language("en")
    book.add_author("Brothers Grimm")
    items = []
    for i, (head, body) in enumerate(chapters(paras)):
        c = epub.EpubHtml(title=head, file_name=f"chap_{i + 1}.xhtml", lang="en")
        c.content = f"<h1>{head}</h1>" + "".join(f"<p>{p}</p>" for p in body)
        book.add_item(c)
        items.append(c)
    book.toc = items
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]
    epub.write_epub(str(out), book)
    return out


def make_unseen_pdf(out: Path) -> Path:
    """A second public-domain story with no curated data and no PDF metadata ("Robert of Sicily",
    Sara Cone Bryant, 1918): the app has to read everything, title and author included, from the page."""
    from fpdf import FPDF
    src = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "robert_of_sicily.txt"
    title, byline, *paras = [" ".join(p.split()) for p in src.read_text().split("\n\n") if p.strip()]
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Times", "B", 20)
    pdf.multi_cell(180, 11, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Times", "I", 11)
    pdf.multi_cell(180, 7, byline, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Times", size=11)
    for p in paras:
        pdf.multi_cell(180, 6, p, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
    pdf.output(str(out))
    return out


def main(dest: str) -> None:
    d = Path(dest)
    d.mkdir(parents=True, exist_ok=True)
    for f in (make_pdf(d / "elves_and_the_shoemaker.pdf"), make_epub(d / "elves_and_the_shoemaker.epub"),
              make_docx(d / "elves_and_the_shoemaker.docx"), make_unseen_pdf(d / "robert_of_sicily.pdf")):
        print(f"wrote {f} ({f.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "samples")
