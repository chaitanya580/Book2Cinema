"""The MVP acceptance workflow, end to end, through the public API with the real worker and FFmpeg.

register → upload PDF → real text extraction → analysis → characters (+ reference image) → approve →
customize → screenplay → review/edit → approve → storyboard → approve → estimate → confirm → background
jobs → FFmpeg → verified MP4 → theatre playback + download → logout → login → project still there.
"""
from __future__ import annotations

import json
import subprocess
import urllib.parse

from tests.conftest import SAMPLES, run_jobs, signup


def _get_media(client, url: str) -> bytes:
    parsed = urllib.parse.urlparse(url)
    r = client.get(f"{parsed.path}?{parsed.query}")
    assert r.status_code == 200, (r.status_code, r.text[:200])
    return r.content


def test_full_workflow_pdf(client, tmp_path):
    acct = signup(client)
    h = acct["headers"]
    assert acct["user"]["credits_balance"] == 500

    # upload (+ rights declaration)
    pdf = (SAMPLES / "elves_and_the_shoemaker.pdf").read_bytes()
    r = client.post("/api/books", headers=h, files={"file": ("Elves.pdf", pdf, "application/pdf")},
                    data={"rights_basis": "public_domain", "rights_confirmed": "true"})
    assert r.status_code == 201, r.text
    book_id, movie_id = r.json()["book"]["id"], r.json()["movie"]["id"]

    # background extraction + analysis
    assert run_jobs() >= 2
    book = client.get(f"/api/books/{book_id}", headers=h).json()
    assert book["status"] == "analyzed"
    assert book["word_count"] > 700
    assert [c["title"] for c in book["chapters"]][0].startswith("Chapter I")
    ch = client.get(f"/api/books/{book_id}/chapters/0", headers=h).json()
    assert "honest shoemaker" in ch["content"]  # the actual text, not the filename

    an = client.get(f"/api/books/{book_id}/analysis", headers=h).json()["analysis"]
    assert an["is_simulated"] is True and "non-AI" in an["provider"]
    assert any("Shoemaker" in c["name"] for c in an["data"]["characters"])

    # user corrects the summary, then approves
    r = client.patch(f"/api/analyses/{an['id']}", headers=h, json={"genre": "Fairy tale"})
    assert r.status_code == 200 and r.json()["data"]["genre"] == "Fairy tale"
    assert client.post(f"/api/analyses/{an['id']}/approve", headers=h).json()["status"] == "approved"

    # screenplay is blocked until characters are approved
    r = client.post(f"/api/movies/{movie_id}/screenplay/generate", headers=h)
    assert r.status_code == 409

    chars = client.get(f"/api/books/{book_id}/characters", headers=h).json()["characters"]
    assert chars
    main = chars[0]
    r = client.patch(f"/api/characters/{main['id']}", headers=h,
                     json={"physical_appearance": "Lean elderly craftsman with a leather apron"})
    assert r.status_code == 200
    r = client.post(f"/api/characters/{main['id']}/images", headers=h, json={"style": "illustrated_storybook"})
    assert r.status_code == 202
    run_jobs()
    main = client.get(f"/api/books/{book_id}/characters", headers=h).json()["characters"][0]
    assert main["references"] and main["references"][0]["is_primary"]
    assert main["references"][0]["asset"]["is_simulated"] is True
    img = _get_media(client, main["references"][0]["asset"]["url"])
    assert img[:8] == b"\x89PNG\r\n\x1a\n"
    for c in client.get(f"/api/books/{book_id}/characters", headers=h).json()["characters"]:
        assert client.post(f"/api/characters/{c['id']}/approve", headers=h).status_code == 200

    # customization must be saved before the screenplay
    assert client.post(f"/api/movies/{movie_id}/screenplay/generate", headers=h).status_code == 409
    r = client.patch(f"/api/movies/{movie_id}", headers=h, json={
        "title": "The Midnight Cobblers",
        "settings": {"visual_style": "illustrated_storybook", "adaptation_mode": "faithful", "language": "English",
                     "aspect_ratio": "16:9", "narration": "balanced", "dialogue": "book", "subtitles": "burned",
                     "preferred_ending": "", "target_runtime_sec": 90}})
    assert r.status_code == 200, r.text

    # screenplay
    assert client.post(f"/api/movies/{movie_id}/screenplay/generate", headers=h).status_code == 202
    run_jobs()
    sp = client.get(f"/api/movies/{movie_id}/screenplay", headers=h).json()["screenplay"]
    assert sp and len(sp["scenes"]) >= 3
    first = sp["scenes"][0]
    for key in ("scene_number", "title", "location", "time_of_day", "characters", "description", "camera_direction",
                "visual_description", "dialogue", "narration", "audio_instructions", "duration_sec", "continuity"):
        assert key in first
    # edit a scene → deterministic continuity re-check; unknown speaker is flagged
    r = client.patch(f"/api/scenes/{first['id']}", headers=h,
                     json={"dialogue": [{"character": "Mysterious Stranger", "line": "Hello.", "direction": ""}]})
    assert r.status_code == 200 and r.json()["continuity"]["status"] == "warning"
    client.patch(f"/api/scenes/{first['id']}", headers=h, json={"dialogue": []})
    assert client.post(f"/api/movies/{movie_id}/screenplay/approve", headers=h).json()["status"] == "approved"

    # production is impossible before the storyboard is approved
    est = client.get(f"/api/movies/{movie_id}/production/estimate", headers=h).json()
    assert est["blockers"]

    # storyboard
    assert client.post(f"/api/movies/{movie_id}/storyboard/generate", headers=h).status_code == 202
    run_jobs()
    sb = client.get(f"/api/movies/{movie_id}/storyboard", headers=h).json()
    assert all(s["storyboard"] and s["storyboard"]["image"]["url"] for s in sb["scenes"])
    assert all(len(s["storyboard"]["shots"]) >= 1 for s in sb["scenes"])
    # regenerate one scene, then approve individually + all
    target = sb["scenes"][1]
    assert client.post(f"/api/scenes/{target['id']}/storyboard/regenerate", headers=h).status_code == 202
    run_jobs()
    sb = client.get(f"/api/movies/{movie_id}/storyboard", headers=h).json()
    assert sb["scenes"][1]["storyboard"]["version"] == 2
    assert client.post(f"/api/scenes/{target['id']}/storyboard/approve", headers=h).status_code == 200
    r = client.post(f"/api/movies/{movie_id}/storyboard/approve-all", headers=h)
    assert r.json()["status"] == "ready"

    # estimate + explicit confirmation
    est = client.get(f"/api/movies/{movie_id}/production/estimate", headers=h).json()
    assert not est["blockers"] and est["estimate"]["total_cents"] == 0  # demo providers cost nothing
    assert set(est["estimate"]["simulated_stages"]) >= {"video", "voice", "music"}
    bad = client.post(f"/api/movies/{movie_id}/production", headers=h,
                      json={"confirm_token": "stale-token-xyz", "accept_cost": True})
    assert bad.status_code == 409
    r = client.post(f"/api/movies/{movie_id}/production", headers=h,
                    json={"confirm_token": est["confirm_token"], "accept_cost": True})
    assert r.status_code == 202, r.text
    # a duplicate confirmation must not start a second production
    assert client.post(f"/api/movies/{movie_id}/production", headers=h,
                       json={"confirm_token": est["confirm_token"], "accept_cost": True}).status_code == 409

    prog = client.get(f"/api/movies/{movie_id}/production", headers=h).json()
    assert prog["movie"]["status"] == "producing"
    run_jobs()
    prog = client.get(f"/api/movies/{movie_id}/production", headers=h).json()
    assert prog["movie"]["status"] == "completed", json.dumps(prog["jobs"], indent=1)[:2000]
    assert prog["overall_progress"] == 100
    assert all(j["status"] == "COMPLETED" for j in prog["jobs"])

    # theatre: verified MP4, playable + downloadable
    th = client.get(f"/api/movies/{movie_id}/theatre", headers=h).json()
    render = th["render"]
    assert render["status"] == "verified" and render["includes_simulated"] is True
    assert render["width"] == 1280 and render["height"] == 720
    video = _get_media(client, render["video_url"])
    out = tmp_path / "movie.mp4"
    out.write_bytes(video)
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams",
                                       "-show_format", str(out)], capture_output=True, text=True, check=True).stdout)
    kinds = {s["codec_type"] for s in probe["streams"]}
    assert kinds == {"video", "audio"}
    assert float(probe["format"]["duration"]) > 30
    assert "attachment" in client.get(urllib.parse.urlparse(render["download_url"]).path + "?" +
                                      urllib.parse.urlparse(render["download_url"]).query).headers[
        "content-disposition"]
    vtt = _get_media(client, render["subtitles_url"]).decode()
    assert vtt.startswith("WEBVTT") and "-->" in vtt
    assert _get_media(client, render["poster_url"])[:2] == b"\xff\xd8"

    # dashboard filters
    assert [m["id"] for m in client.get("/api/movies?status=completed", headers=h).json()] == [movie_id]
    assert client.get("/api/movies?status=failed", headers=h).json() == []

    # logout revokes the token; logging back in shows the same project
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.get("/api/me", headers=h).status_code == 401
    login = client.post("/api/auth/login", json={"email": acct["email"], "password": "s3cret-pass"}).json()
    h2 = {"Authorization": f"Bearer {login['access_token']}"}
    movies = client.get("/api/movies", headers=h2).json()
    assert movies[0]["id"] == movie_id and movies[0]["status"] == "completed"
    assert client.get(f"/api/movies/{movie_id}/theatre", headers=h2).status_code == 200
