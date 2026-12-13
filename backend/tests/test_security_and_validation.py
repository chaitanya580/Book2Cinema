from __future__ import annotations

import io
import time
import zipfile

import pytest

from app.services.extraction import ExtractionError, detect_format, extract_book
from app.storage import sign_local, verify_local_signature
from tests.conftest import SAMPLES, run_jobs, signup


def _upload(client, h, name, data, mime="application/pdf", basis="public_domain", confirmed="true"):
    return client.post("/api/books", headers=h, files={"file": (name, data, mime)},
                       data={"rights_basis": basis, "rights_confirmed": confirmed})


# --------------------------------------------------------------------------- auth
def test_requires_auth(client):
    assert client.get("/api/movies").status_code == 401
    assert client.get("/api/movies", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_signup_validation_and_duplicates(client):
    assert client.post("/api/auth/signup", json={"email": "x@example.com", "password": "short"}).status_code == 422
    assert client.post("/api/auth/signup", json={"email": "x@example.com", "password": "allletters"}).status_code == 422
    acct = signup(client, "dupe@example.com")
    assert acct["user"]["role"] == "user"
    r = client.post("/api/auth/signup", json={"email": "DUPE@example.com", "password": "s3cret-pass"})
    assert r.status_code == 409
    assert client.post("/api/auth/login", json={"email": "dupe@example.com", "password": "wrong-pass1"}
                       ).status_code == 401


def test_password_reset_flow(client):
    signup(client, "forgetful@example.com")
    r = client.post("/api/auth/forgot-password", json={"email": "forgetful@example.com"}).json()
    token = r["dev_reset_url"].split("token=")[1]
    # unknown emails get the same answer (no account enumeration)
    assert "dev_reset_url" not in client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"}).json()
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "n3w-password"}).status_code == 200
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "n3w-password"}).status_code == 400
    assert client.post("/api/auth/login", json={"email": "forgetful@example.com", "password": "n3w-password"}
                       ).status_code == 200


def test_profile_update(client):
    acct = signup(client)
    r = client.patch("/api/me", headers=acct["headers"], json={"display_name": "Ada"})
    assert r.json()["display_name"] == "Ada"


# --------------------------------------------------------------------------- isolation
def test_users_cannot_see_each_others_projects(client):
    a, b = signup(client), signup(client)
    r = _upload(client, a["headers"], "a.pdf", (SAMPLES / "elves_and_the_shoemaker.pdf").read_bytes())
    book_id, movie_id = r.json()["book"]["id"], r.json()["movie"]["id"]
    run_jobs()
    for path in (f"/api/books/{book_id}", f"/api/books/{book_id}/analysis", f"/api/books/{book_id}/characters",
                 f"/api/movies/{movie_id}", f"/api/movies/{movie_id}/screenplay", f"/api/movies/{movie_id}/theatre",
                 f"/api/books/{book_id}/chapters/0"):
        assert client.get(path, headers=b["headers"]).status_code == 404, path
    assert client.delete(f"/api/books/{book_id}", headers=b["headers"]).status_code == 404
    assert client.get("/api/movies", headers=b["headers"]).json() == []
    assert client.get("/api/admin/overview", headers=b["headers"]).status_code == 403


def test_signed_media_urls():
    exp = int(time.time()) + 60
    sig = sign_local("u/movie.mp4", exp, None)
    assert verify_local_signature("u/movie.mp4", exp, None, sig)
    assert not verify_local_signature("u/other.mp4", exp, None, sig)
    assert not verify_local_signature("u/movie.mp4", int(time.time()) - 1, None, sign_local("u/movie.mp4",
                                                                                         int(time.time()) - 1, None))


def test_media_requires_valid_signature(client):
    r = client.get("/api/media/local/x/movie.mp4?exp=9999999999&sig=forged")
    assert r.status_code == 403
    r = client.get("/api/media/local/../../etc/passwd?exp=9999999999&sig=x")
    assert r.status_code in (403, 404)


# --------------------------------------------------------------------------- upload validation
def test_upload_requires_rights_declaration(client):
    acct = signup(client)
    pdf = (SAMPLES / "elves_and_the_shoemaker.pdf").read_bytes()
    assert _upload(client, acct["headers"], "a.pdf", pdf, confirmed="false").status_code == 400
    assert _upload(client, acct["headers"], "a.pdf", pdf, basis="i-own-a-copy").status_code == 400


@pytest.mark.parametrize("name,data,mime", [
    ("evil.exe", b"MZ\x90\x00", "application/octet-stream"),
    ("fake.pdf", b"this is not a pdf at all", "application/pdf"),
    ("fake.epub", b"PK\x03\x04garbage", "application/epub+zip"),
    ("story.txt", b"plain text", "text/plain"),
    ("empty.pdf", b"", "application/pdf"),
])
def test_upload_rejects_bad_files(client, name, data, mime):
    acct = signup(client)
    r = _upload(client, acct["headers"], name, data, mime)
    assert r.status_code == 415, r.text


def test_upload_size_limit(client, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    acct = signup(client)
    r = _upload(client, acct["headers"], "a.pdf", (SAMPLES / "elves_and_the_shoemaker.pdf").read_bytes())
    assert r.status_code == 413


def test_upload_rate_limit(client, monkeypatch):
    acct = signup(client)
    from app.core.ratelimit import limiter
    for _ in range(25):
        limiter._hits[f"upload:testclient"].append(time.monotonic())
    r = _upload(client, acct["headers"], "a.pdf", (SAMPLES / "elves_and_the_shoemaker.pdf").read_bytes())
    assert r.status_code == 429


def test_malformed_file_fails_extraction_job_visibly(client):
    """A PDF that passes the magic-byte check but has no text: the job fails and the book shows why."""
    acct = signup(client)
    bogus = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    r = _upload(client, acct["headers"], "bogus.pdf", bogus)
    assert r.status_code == 201
    run_jobs()
    book = client.get(f"/api/books/{r.json()['book']['id']}", headers=acct["headers"]).json()
    assert book["status"] == "failed" and book["error_message"]
    assert client.get("/api/movies", headers=acct["headers"]).json()[0]["book"]["status"] == "failed"


# --------------------------------------------------------------------------- extraction units
def test_extract_all_formats_produce_same_story():
    words = {}
    for ext in ("pdf", "epub", "docx"):
        b = extract_book(f"x.{ext}", (SAMPLES / f"elves_and_the_shoemaker.{ext}").read_bytes())
        assert "two tiny elves" in b.full_text
        assert b.title == "The Elves and the Shoemaker"
        words[ext] = b.word_count
    assert max(words.values()) - min(words.values()) < 40


def test_zip_bomb_guard():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (310 * 1024 * 1024))
    with pytest.raises(ExtractionError, match="unreasonable"):
        detect_format("bomb.docx", buf.getvalue())


def test_too_short_text_rejected():
    with pytest.raises(ExtractionError, match="at least 150"):
        extract_book("x.txt", b"Once upon a time. The end.")
