"""A story the app has never seen (no curated data exists for it) must be read from its own text.

Uses "Robert of Sicily" (Sara Cone Bryant, 1918, public domain) as a PDF *without* metadata, so the title and
author have to come from the page itself.
"""
from __future__ import annotations

import io
from pathlib import Path

from tests.conftest import run_jobs, signup

from app.services import storytext as st
from app.services.chapters import detect_chapters
from app.services.extraction import extract_book
from app.services.intelligence import HeuristicIntelligence

FIXTURE = Path(__file__).parent / "fixtures" / "robert_of_sicily.txt"


def story_pdf() -> bytes:
    from fpdf import FPDF
    title, byline, *paras = [" ".join(p.split()) for p in FIXTURE.read_text().split("\n\n") if p.strip()]
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(180, 9, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=11)
    pdf.multi_cell(180, 6, byline, new_x="LMARGIN", new_y="NEXT")
    for p in paras:
        pdf.multi_cell(180, 6, p, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
    buf = io.BytesIO()
    pdf.output(buf)
    return buf.getvalue()


def test_front_matter_is_metadata_not_story_text():
    book = extract_book("upload.pdf", story_pdf())
    assert book.title == "Robert of Sicily" and book.author == "Sara Cone Bryant"
    assert book.full_text.startswith("An old legend says")
    chapters = detect_chapters(book)
    assert chapters[0].title == "Robert of Sicily"


def test_cast_merges_aliases_and_rejects_places():
    text = FIXTURE.read_text()
    cast = st.find_cast(text)
    names = [m.name for m in cast]
    assert names[0] == "Robert" and {"king", "jester"} <= cast[0].roles  # "a king named Robert", later the jester
    for not_a_person in ("Sicily", "Rome", "Latin", "Allemaine", "Robert's", "King"):
        assert not_a_person not in names
    assert "The Angel" in names and "The Pope" in names
    assert st.find_locations(text).most_common(1)[0][0] == "Sicily"


def test_heuristic_analysis_uses_only_the_text():
    book = extract_book("upload.pdf", story_pdf())
    chapters = [(c.index, c.title, c.content) for c in detect_chapters(book)]
    h = HeuristicIntelligence()
    analyses = [h.analyze_chapter(t, c, "").value for _, t, c in chapters]
    data = h.synthesize(book.title, book.author, chapters, analyses).value
    robert = data.characters[0]
    assert robert.name == "Robert"
    assert "robes" in robert.clothing  # "He was dressed in the king's royal robes"
    assert "proud" in robert.personality
    assert any("brother" in r.relation and "Pope" in r.character_b for r in data.relationships)
    assert "Legend" in data.genre and "not AI" in data.genre
    assert "pride and humility" in data.themes
    # the original ending is preserved, not paraphrased or replaced
    assert data.ending.endswith("absorbed in silent prayer.")
    assert "I am an angel" in data.ending
    full = book.full_text
    for e in data.timeline:
        assert e.event in " ".join(full.split())  # every event is a sentence from the book
    # nothing from the bundled demo story leaks in
    blob = data.model_dump_json().lower()
    assert "shoemaker" not in blob and "elves" not in blob


def test_upload_of_unseen_story_runs_on_its_own_text(client):
    acct = signup(client)
    h = acct["headers"]
    r = client.post("/api/books", headers=h, files={"file": ("robert.pdf", story_pdf(), "application/pdf")},
                    data={"rights_basis": "public_domain", "rights_confirmed": "true"})
    assert r.status_code == 201, r.text
    book_id, movie_id = r.json()["book"]["id"], r.json()["movie"]["id"]
    run_jobs()
    book = client.get(f"/api/books/{book_id}", headers=h).json()
    assert book["title"] == "Robert of Sicily" and book["author"] == "Sara Cone Bryant"
    assert client.get(f"/api/movies/{movie_id}", headers=h).json()["title"] == "Robert of Sicily"
    an = client.get(f"/api/books/{book_id}/analysis", headers=h).json()["analysis"]
    assert an["is_simulated"] is True and "Curated" not in an["provider"]
    assert an["data"]["characters"][0]["name"] == "Robert"
    client.post(f"/api/analyses/{an['id']}/approve", headers=h)
    for c in client.get(f"/api/books/{book_id}/characters", headers=h).json()["characters"]:
        client.post(f"/api/characters/{c['id']}/approve", headers=h)
    client.patch(f"/api/movies/{movie_id}", headers=h, json={"settings": {
        "visual_style": "fantasy_cinema", "adaptation_mode": "faithful", "language": "English", "aspect_ratio": "16:9",
        "narration": "balanced", "dialogue": "book", "subtitles": "burned", "preferred_ending": "",
        "target_runtime_sec": 120}})
    assert client.post(f"/api/movies/{movie_id}/screenplay/generate", headers=h).status_code == 202
    run_jobs()
    sp = client.get(f"/api/movies/{movie_id}/screenplay", headers=h).json()["screenplay"]
    assert "Curated" not in sp["provider"]
    text = " ".join(FIXTURE.read_text().split())
    scenes = sp["scenes"]
    assert len(scenes) >= 3
    assert any("Robert" in s["characters"] for s in scenes)
    quoted = [d["line"] for s in scenes for d in s["dialogue"]]
    assert quoted and all(q in text for q in quoted)  # dialogue is the book's own
    assert len(set(quoted)) == len(quoted)  # each scene adapts its own passage, nothing is repeated
    assert len({s["narration"] for s in scenes}) == len(scenes)
    for s in scenes:  # spoken words fit the scene, so the film keeps to the requested runtime
        words = len(s["narration"].split()) + sum(len(d["line"].split()) for d in s["dialogue"])
        assert words / 2.4 <= s["duration_sec"] + 1, (s["scene_number"], words, s["duration_sec"])
    assert abs(sum(s["duration_sec"] for s in scenes) - 120) < 15
    assert "silent prayer" in scenes[-1]["description"] + scenes[-1]["narration"] or \
        "prayer" in " ".join(s["description"] + s["narration"] for s in scenes[-2:])
