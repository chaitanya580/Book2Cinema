"""Phase 3: production mode, approved references, AI poster, Replicate prediction resume, word-timed
subtitles, production kind and the admin real/demo split. External APIs are never called: paid providers
are fakes that report themselves as real (is_simulated=False) and HTTP is mocked."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import httpx
import pytest
from PIL import Image
from sqlalchemy import select, update

from app.core.config import Settings
from app.db.models import (Character, GeneratedAsset, GenerationJob, Movie, MovieRender, Profile, Scene,
                           Screenplay, Storyboard, StoryAnalysis, UsageRecord)
from app.db.session import SessionLocal
from app.jobs import queue
from app.jobs.handlers import Ctx, JobPredictionStore, approved_references
from app.providers.base import MediaResult, Usage
from app.providers.demo import DemoImage
from app.providers.media import ReplicateClient, prediction_key, prediction_store
from app.providers.registry import Providers, get_providers
from app.services.production_status import production_kind
from app.services.subtitles import cues_from_words, words_from_alignment
from app.storage import get_storage
from tests.conftest import run_jobs, signup
from tests.test_pipeline_reliability import FlakyPaidVideo, _fast_retry


# --------------------------------------------------------------------------- production mode
def test_ai_mode_refuses_missing_keys_and_never_uses_demo(monkeypatch):
    s = Settings(production_mode="ai", anthropic_api_key="", replicate_api_token="", elevenlabs_api_key="")
    problems = s.validate_production()
    assert {"PRODUCTION_MODE=ai requires ANTHROPIC_API_KEY", "PRODUCTION_MODE=ai requires REPLICATE_API_TOKEN",
            "PRODUCTION_MODE=ai requires ELEVENLABS_API_KEY"} <= set(problems)
    import app.providers.registry as reg
    monkeypatch.setattr(reg, "get_settings", lambda: s)
    with pytest.raises(RuntimeError, match="PRODUCTION_MODE=ai requires"):
        reg.get_providers.__wrapped__()
    ok = Settings(production_mode="ai", anthropic_api_key="k", replicate_api_token="r", elevenlabs_api_key="e")
    assert not [p for p in ok.validate_production() if "PRODUCTION_MODE" in p]
    import app.providers.llm as llm_mod
    monkeypatch.setattr(reg, "get_settings", lambda: ok)
    monkeypatch.setattr(llm_mod, "get_settings", lambda: ok)
    p = reg.get_providers.__wrapped__()  # builds clients only; no request is made
    assert p.llm is not None and not p.any_simulated


def test_demo_mode_ignores_keys(monkeypatch):
    s = Settings(production_mode="demo", anthropic_api_key="k", replicate_api_token="r", elevenlabs_api_key="e")
    import app.providers.registry as reg
    monkeypatch.setattr(reg, "get_settings", lambda: s)
    p = reg.get_providers.__wrapped__()
    assert p.llm is None and all(x.is_simulated for x in (p.image, p.video, p.voice, p.music, p.sfx))


# --------------------------------------------------------------------------- Replicate prediction resume
class DictStore:
    def __init__(self, data: dict | None = None) -> None:
        self.data = dict(data or {})

    def get(self, key):
        return self.data.get(key)

    def set(self, key, pid):
        self.data[key] = pid


def _replicate(handler) -> ReplicateClient:
    return ReplicateClient("r8", 10, 10, transport=httpx.MockTransport(handler))


def test_retry_resumes_the_paid_prediction_instead_of_creating_a_new_one():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path))
        if req.method == "GET" and req.url.path == "/v1/predictions/p1":
            return httpx.Response(200, json={"id": "p1", "status": "succeeded", "output": "https://x/out.mp4",
                                             "urls": {"get": "https://api.replicate.com/v1/predictions/p1"}})
        return httpx.Response(500)

    inputs = {"prompt": "a king in rags", "duration": 5}
    store = DictStore({prediction_key("kwaivgi/kling-v2.1", inputs): "p1"})
    token = prediction_store.set(store)
    try:
        assert _replicate(handler).run("kwaivgi/kling-v2.1", inputs) == "https://x/out.mp4"
    finally:
        prediction_store.reset(token)
    assert calls == [("GET", "/v1/predictions/p1")]  # no POST: nothing paid twice


def test_new_prediction_id_is_stored_and_failed_ones_are_not_resumed():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path))
        if req.method == "GET" and req.url.path == "/v1/predictions/old":
            return httpx.Response(200, json={"id": "old", "status": "failed", "error": "boom"})
        if req.method == "POST":
            return httpx.Response(201, json={"id": "new", "status": "succeeded", "output": ["https://x/a.png"],
                                             "urls": {"get": "https://api.replicate.com/v1/predictions/new"}})
        return httpx.Response(404)

    inputs = {"prompt": "castle"}
    key = prediction_key("m/x", inputs)
    store = DictStore({key: "old"})
    token = prediction_store.set(store)
    try:
        assert _replicate(handler).run("m/x", inputs) == "https://x/a.png"
    finally:
        prediction_store.reset(token)
    assert ("POST", "/v1/models/m/x/predictions") in calls
    assert store.data[key] == "new"


def test_job_prediction_store_survives_on_the_job_row(client):
    acct = signup(client)
    with SessionLocal() as db:
        job = queue.enqueue(db, user_id=uuid.UUID(acct["user"]["id"]), job_type="produce_scene", stage="production",
                            idempotency_key=f"t:{uuid.uuid4()}")
        jid = job.id
    store = JobPredictionStore(jid)
    store.set("k1", "pred-123")
    assert JobPredictionStore(jid).get("k1") == "pred-123"  # a fresh store (a retry) sees it
    with SessionLocal() as db:
        assert db.get(GenerationJob, jid).result["replicate_predictions"] == {"k1": "pred-123"}


# --------------------------------------------------------------------------- word-timed subtitles
def test_alignment_to_words_and_cues():
    text = "My lord, I am the King of Sicily, brother of the Pope and of the Emperor himself."
    starts = [i * 0.05 for i in range(len(text))]
    words = words_from_alignment(list(text), starts, [s + 0.05 for s in starts])
    assert words[0] == ["My", 0.0, 0.1] and words[-1][0] == "himself."
    cues = cues_from_words(words, 10.0, "Robert", max_chars=40)
    assert len(cues) >= 2 and all(len(c.text) <= 40 for c in cues)
    assert cues[0].start == 10.0 and cues[-1].end == pytest.approx(10.0 + len(text) * 0.05, abs=0.01)
    assert all(a.end <= b.start for a, b in zip(cues, cues[1:]))  # cut at real word boundaries
    assert " ".join(c.text for c in cues) == text


# --------------------------------------------------------------------------- full paid flow
class FakePaidImage(DemoImage):
    """Reports itself as a real image provider; draws locally."""
    name = "fakeimg"
    is_simulated = False

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def describe(self) -> dict:
        return {"provider": "Fake paid image", "model": "fake", "simulated": False}

    def generate(self, **kw) -> MediaResult:
        self.calls.append(kw)
        if kw["aspect_ratio"] == "2:3":
            Image.new("RGB", (832, 1248), (90, 60, 40)).save(kw["out"])
            res = MediaResult(kw["out"], "image/png", Usage("fakeimg", kw["operation"], "fake", 1, "images", 4))
        else:
            res = super().generate(**kw)
            res.usage = Usage("fakeimg", kw["operation"], "fake", 1, "images", 4)
        res.is_simulated, res.provider = False, "fakeimg"
        return res


@pytest.fixture
def paid_media(monkeypatch):
    base = get_providers()
    video, image = FlakyPaidVideo(fail_times=1), FakePaidImage()
    patched = Providers(llm=base.llm, image=image, video=video, voice=base.voice, music=base.music, sfx=base.sfx)
    import app.api.admin as admin_mod
    import app.api.movies as movies_mod
    import app.jobs.handlers as handlers_mod
    import app.providers.registry as reg
    for mod in (reg, movies_mod, handlers_mod, admin_mod):
        monkeypatch.setattr(mod, "get_providers", lambda: patched)
    monkeypatch.setattr(queue, "retry_or_fail", _fast_retry)
    return image


def _ready_project_with_portraits(client) -> tuple[dict, str]:
    """The demo project, but with a generated and approved portrait for every character, as a user would."""
    acct = signup(client)
    h = acct["headers"]
    r = client.post("/api/demo/project", headers=h)
    movie_id, book_id = r.json()["movie"]["id"], r.json()["book"]["id"]
    run_jobs()
    an = client.get(f"/api/books/{book_id}/analysis", headers=h).json()["analysis"]
    client.post(f"/api/analyses/{an['id']}/approve", headers=h)
    chars = client.get(f"/api/books/{book_id}/characters", headers=h).json()["characters"]
    for c in chars:
        assert client.post(f"/api/characters/{c['id']}/images", headers=h, json={}).status_code == 202
    run_jobs()
    for c in chars:
        client.post(f"/api/characters/{c['id']}/approve", headers=h)
    settings = client.get(f"/api/movies/{movie_id}", headers=h).json()["settings"]
    settings = {k: v for k, v in settings.items() if k in ("visual_style", "adaptation_mode", "language",
                                                           "aspect_ratio", "narration", "dialogue", "subtitles",
                                                           "preferred_ending", "target_runtime_sec")}
    assert client.patch(f"/api/movies/{movie_id}", headers=h, json={"settings": settings}).status_code == 200
    r = client.post(f"/api/movies/{movie_id}/screenplay/generate", headers=h)
    assert r.status_code == 202, r.text
    run_jobs()
    sp = client.get(f"/api/movies/{movie_id}/screenplay", headers=h).json()["screenplay"]
    for sc in sp["scenes"]:
        client.patch(f"/api/scenes/{sc['id']}", headers=h, json={"duration_sec": 5})
    client.post(f"/api/movies/{movie_id}/screenplay/approve", headers=h)
    client.post(f"/api/movies/{movie_id}/storyboard/generate", headers=h)
    run_jobs()
    assert client.post(f"/api/movies/{movie_id}/storyboard/approve-all", headers=h).json()["status"] == "ready"
    return acct, movie_id


def test_paid_flow_poster_references_kind_and_admin(client, paid_media):
    acct, movie_id = _ready_project_with_portraits(client)
    h = acct["headers"]
    mid = uuid.UUID(movie_id)

    # storyboards used only approved references, and say so
    with SessionLocal() as db:
        frames = db.scalars(select(GeneratedAsset).where(GeneratedAsset.movie_id == mid,
                                                         GeneratedAsset.asset_type == "storyboard_image")).all()
        assert frames and all(not f.is_simulated for f in frames)
        assert any(f.metadata_["character_references"] for f in frames)
        assert all(f.metadata_["references_unapproved"] == [] for f in frames)

    est = client.get(f"/api/movies/{movie_id}/production/estimate", headers=h).json()
    client.post(f"/api/movies/{movie_id}/production", headers=h,
                json={"confirm_token": est["confirm_token"], "accept_cost": True})
    run_jobs()
    proj = client.get(f"/api/movies/{movie_id}", headers=h).json()
    assert proj["status"] == "completed"
    # real video + images, but demo voices/music and the non-AI curated story → honest "mixed"
    assert proj["production_kind"]["kind"] == "mixed_completed"
    listed = next(m for m in client.get("/api/movies", headers=h).json() if m["id"] == movie_id)
    assert listed["production_kind"]["kind"] == "mixed_completed"

    # AI key art became the poster and thumbnail
    poster_calls = [c for c in paid_media.calls if c["operation"] == "poster_image"]
    assert len(poster_calls) == 1 and "no text" in poster_calls[0]["prompt"]
    with SessionLocal() as db:
        art = db.scalar(select(GeneratedAsset).where(GeneratedAsset.movie_id == mid,
                                                     GeneratedAsset.asset_type == "poster_art"))
        assert art is not None and not art.is_simulated
        poster = db.scalar(select(GeneratedAsset).where(GeneratedAsset.movie_id == mid,
                                                        GeneratedAsset.asset_type == "poster"))
        thumb = db.scalar(select(GeneratedAsset).where(GeneratedAsset.movie_id == mid,
                                                       GeneratedAsset.asset_type == "thumbnail"))
        assert poster.metadata_["source"] == "AI key art" and thumb.metadata_["source"] == "AI key art"
        st = get_storage()
        with Image.open(st.path_for(poster.storage_path)) as im:  # local storage in tests
            assert im.size == (800, 1200)
        with Image.open(st.path_for(thumb.storage_path)) as im:
            assert im.size == (640, 360)

    # admin: real vs demo vs failed calls, cost source, real-call success rate
    with SessionLocal() as db:  # make this account an administrator
        p = db.scalar(select(Profile).where(Profile.email == acct["email"]))
        p.role = "admin"
        db.commit()
    ov = client.get("/api/admin/overview", headers=h).json()
    vid = next(u for u in ov["usage"] if u["provider"] == "fakepaid" and u["real_calls"])
    assert vid["cost_cents"] > 0 and vid["cost_source"] == "estimated" and vid["demo_calls"] == 0
    assert any(u["provider"] == "fakepaid" and u["failed_calls"] >= 1 for u in ov["usage"])
    demo_rows = [u for u in ov["usage"] if u["provider"] == "demo"]
    assert demo_rows and all(u["real_calls"] == 0 and u["cost_source"] == "none" for u in demo_rows)
    rate = next(r for r in ov["real_call_success"] if r["provider"] == "fakepaid")
    assert rate["failed"] >= 1 and 0 < rate["success_rate"] < 100
    assert all(r["provider"] != "demo" for r in ov["real_call_success"])
    assert ov["movies_by_kind"].get("mixed_completed", 0) >= 1

    # the same facts flipped: all real → ai_completed; all demo → demo_completed; failed midway → partial
    with SessionLocal() as db:
        m = db.get(Movie, mid)
        sp = db.scalar(select(Screenplay).where(Screenplay.movie_id == mid, Screenplay.status == "approved"))
        for flag in (False, True):
            db.execute(update(GeneratedAsset).where(GeneratedAsset.movie_id == mid).values(is_simulated=flag))
            db.execute(update(UsageRecord).where(UsageRecord.movie_id == mid).values(is_simulated=flag))
            db.execute(update(MovieRender).where(MovieRender.movie_id == mid).values(includes_simulated=flag))
            db.execute(update(StoryAnalysis).where(StoryAnalysis.id == m.analysis_id).values(is_simulated=flag))
            db.execute(update(Screenplay).where(Screenplay.id == sp.id).values(is_simulated=flag))
            db.commit()
            assert production_kind(db, m)["kind"] == ("demo_completed" if flag else "ai_completed")
        m.status = "failed"
        db.commit()
        assert production_kind(db, m)["kind"] == "partially_completed"
        db.execute(update(Scene).where(Scene.screenplay_id == sp.id).values(status="draft"))
        db.commit()
        assert production_kind(db, m)["kind"] == "failed"

        # an unapproved look is never used as a reference
        sb = db.scalar(select(Storyboard).where(Storyboard.movie_id == mid).limit(1))
        sc = db.get(Scene, sb.scene_id)
        names = list(sc.characters)
        ch = db.scalar(select(Character).where(Character.book_id == m.book_id, Character.name == names[0]))
        work = Path(get_storage().path_for("x")).parent / f"refs-test-{uuid.uuid4().hex}"
        ctx = Ctx(db=db, job=None, providers=get_providers(), storage=get_storage(), work=work)  # type: ignore[arg-type]
        refs, missing = approved_references(ctx, m.book_id, names)
        assert names[0] in [n for _, n in refs] and missing == []
        ch.approved = False
        db.commit()
        refs, missing = approved_references(ctx, m.book_id, names)
        assert names[0] not in [n for _, n in refs] and missing == [names[0]]
    assert json.dumps(ov)  # serialisable


def test_render_uses_word_timings_for_subtitles(tmp_path):
    """A real FFmpeg render: a voice line with word timings yields subtitle cues at those times."""
    from app.services import ffmpeg
    from app.services.assembly import SceneInput, VoiceLine, assemble
    clip = tmp_path / "clip.mp4"
    ffmpeg.run(["-f", "lavfi", "-i", "color=c=navy:s=640x360:d=4", "-r", "24", "-pix_fmt", "yuv420p", str(clip)])
    voice = tmp_path / "v.mp3"
    ffmpeg.run(["-f", "lavfi", "-i", "sine=frequency=300:duration=3", str(voice)])
    words = [["Hello", 0.2, 0.6], ["there,", 0.7, 1.1], ["my", 1.6, 1.8], ["friend.", 1.9, 2.6]]
    sc = SceneInput(1, "Test", [clip], [VoiceLine(voice, "Hello there, my friend.", "Robert", words=words)], None, 4.0)
    res = assemble(scenes=[sc], music=None, work=tmp_path / "out", title="T", book_title="B", author="",
                   aspect_ratio="16:9", simulated_notes=[], burn_subtitles=False, credits_lines=[])
    vtt = res.vtt.read_text()
    # the cue starts when "Hello" is spoken and ends when "friend." ends (not at the end of the audio file)
    cue = sc.cues[0]
    assert cue.text == "Hello there, my friend."
    assert cue.end - cue.start == pytest.approx(2.4, abs=0.01)
    assert "ROBERT: Hello there, my friend." in vtt
