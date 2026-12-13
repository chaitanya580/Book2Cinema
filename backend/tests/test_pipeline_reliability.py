"""Retries, idempotency (no double billing), credit holds/refunds, cancellation and the demo project,
using a fake *paid* video provider so cost accounting is exercised."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.db.models import GeneratedAsset, GenerationJob, UsageRecord
from app.db.session import SessionLocal
from app.jobs import queue
from app.providers.base import MediaResult, TransientProviderError, Usage
from app.providers.demo import DemoVideo
from app.providers.registry import Providers, get_providers
from tests.conftest import run_jobs, signup


class FlakyPaidVideo(DemoVideo):
    """Behaves like a paid provider (6¢/s); fails transiently the first `fail_times` calls."""
    name = "fakepaid"
    is_simulated = False

    def __init__(self, fail_times: int = 1) -> None:
        self.fail_times, self.calls = fail_times, 0

    def describe(self) -> dict:
        return {"provider": "Fake paid video", "model": "fake", "simulated": False}

    def generate(self, **kw) -> MediaResult:
        self.calls += 1
        if self.calls <= self.fail_times:
            err = TransientProviderError("simulated 503 from provider")
            err.provider = "fakepaid"  # real adapters always name themselves (see classify_http_error)
            raise err
        res = super().generate(**kw)
        secs = 5 if kw["duration_sec"] <= 5.5 else 10
        res.usage = Usage("fakepaid", "video_clip", "fake", secs, "seconds", secs * 6)
        res.is_simulated, res.provider = False, "fakepaid"
        return res


@pytest.fixture
def paid_video(monkeypatch):
    base = get_providers()
    fake = FlakyPaidVideo(fail_times=1)
    patched = Providers(llm=base.llm, image=base.image, video=fake, voice=base.voice, music=base.music, sfx=base.sfx)
    import app.api.admin as admin_mod
    import app.api.movies as movies_mod
    import app.jobs.handlers as handlers_mod
    import app.providers.registry as reg
    for mod in (reg, movies_mod, handlers_mod, admin_mod):
        monkeypatch.setattr(mod, "get_providers", lambda: patched)
    # no real waiting between retries in tests
    monkeypatch.setattr(queue, "retry_or_fail", _fast_retry)
    return fake


_orig_retry = queue.retry_or_fail


def _fast_retry(db, job, error):
    requeued = _orig_retry(db, job, error)
    if requeued:
        job.run_after = queue.now()
        db.commit()
    return requeued


def _ready_demo_project(client) -> tuple[dict, str]:
    acct = signup(client)
    h = acct["headers"]
    r = client.post("/api/demo/project", headers=h)
    assert r.status_code == 201
    movie_id, book_id = r.json()["movie"]["id"], r.json()["book"]["id"]
    # idempotent: a second click returns the same project
    assert client.post("/api/demo/project", headers=h).json()["movie"]["id"] == movie_id
    run_jobs()
    an = client.get(f"/api/books/{book_id}/analysis", headers=h).json()["analysis"]
    assert an["provider"].startswith("Curated sample")
    assert len(an["data"]["characters"]) == 5
    client.post(f"/api/analyses/{an['id']}/approve", headers=h)
    for c in client.get(f"/api/books/{book_id}/characters", headers=h).json()["characters"]:
        client.post(f"/api/characters/{c['id']}/approve", headers=h)
    settings = client.get(f"/api/movies/{movie_id}", headers=h).json()["settings"]
    settings = {k: v for k, v in settings.items() if k in ("visual_style", "adaptation_mode", "language",
                                                           "aspect_ratio", "narration", "dialogue", "subtitles",
                                                           "preferred_ending", "target_runtime_sec")}
    assert client.patch(f"/api/movies/{movie_id}", headers=h, json={"settings": settings}).status_code == 200
    client.post(f"/api/movies/{movie_id}/screenplay/generate", headers=h)
    run_jobs()
    sp = client.get(f"/api/movies/{movie_id}/screenplay", headers=h).json()["screenplay"]
    assert len(sp["scenes"]) == 8 and sp["provider"].startswith("Curated sample")
    # keep the test fast: trim to the first three scenes by shortening them
    for s in sp["scenes"]:
        client.patch(f"/api/scenes/{s['id']}", headers=h, json={"duration_sec": 5})
    client.post(f"/api/movies/{movie_id}/screenplay/approve", headers=h)
    client.post(f"/api/movies/{movie_id}/storyboard/generate", headers=h)
    run_jobs()
    assert client.post(f"/api/movies/{movie_id}/storyboard/approve-all", headers=h).json()["status"] == "ready"
    return acct, movie_id


def test_transient_failure_retries_without_double_billing(client, paid_video):
    acct, movie_id = _ready_demo_project(client)
    h = acct["headers"]
    est = client.get(f"/api/movies/{movie_id}/production/estimate", headers=h).json()
    total = est["estimate"]["total_cents"]
    assert total > 0 and "video" not in est["estimate"]["simulated_stages"]
    r = client.post(f"/api/movies/{movie_id}/production", headers=h,
                    json={"confirm_token": est["confirm_token"], "accept_cost": True})
    assert r.status_code == 202
    assert client.get("/api/me", headers=h).json()["credits_balance"] == 500 - total  # held

    run_jobs()
    prog = client.get(f"/api/movies/{movie_id}/production", headers=h).json()
    assert prog["movie"]["status"] == "completed"
    assert any(j["retry_count"] >= 1 for j in prog["jobs"])  # the 503 was retried
    with SessionLocal() as db:
        mid = uuid.UUID(movie_id)
        clips = db.scalar(select(func.count()).select_from(GeneratedAsset).where(
            GeneratedAsset.movie_id == mid, GeneratedAsset.asset_type == "video_clip",
            GeneratedAsset.provider == "fakepaid"))
        billed = db.scalars(select(UsageRecord).where(UsageRecord.movie_id == mid, UsageRecord.provider == "fakepaid",
                                                      UsageRecord.success.is_(True))).all()
        # the transient 503 is recorded as a failed call, at zero cost
        failed = db.scalars(select(UsageRecord).where(UsageRecord.movie_id == mid, UsageRecord.provider == "fakepaid",
                                                      UsageRecord.success.is_(False))).all()
        assert failed and all(u.cost_cents == 0 for u in failed)
        keys = [u.idempotency_key for u in billed]
        assert len(keys) == len(set(keys)) == clips  # one usage record per clip, never duplicated
        actual = sum(u.cost_cents for u in billed)
    assert actual <= total
    # unused estimate refunded: balance = 500 - actual
    assert client.get("/api/me", headers=h).json()["credits_balance"] == 500 - actual
    assert client.get(f"/api/movies/{movie_id}", headers=h).json()["actual_cost_cents"] == actual

    # reprocessing a completed job is a no-op thanks to asset idempotency keys
    with SessionLocal() as db:
        n_before = db.scalar(select(func.count()).select_from(UsageRecord))
        job = db.scalar(select(GenerationJob).where(GenerationJob.movie_id == uuid.UUID(movie_id),
                                                    GenerationJob.job_type == "produce_scene").limit(1))
        job.status = queue.PENDING
        db.commit()
    run_jobs()
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(UsageRecord)) == n_before


def test_insufficient_credits_blocks_production(client, paid_video):
    acct, movie_id = _ready_demo_project(client)
    h = acct["headers"]
    with SessionLocal() as db:
        from app.db.models import Profile
        p = db.scalar(select(Profile).where(Profile.email == acct["email"]))
        p.credits_balance = 1
        db.commit()
    est = client.get(f"/api/movies/{movie_id}/production/estimate", headers=h).json()
    assert est["can_afford"] is False
    r = client.post(f"/api/movies/{movie_id}/production", headers=h,
                    json={"confirm_token": est["confirm_token"], "accept_cost": True})
    assert r.status_code == 402
    assert client.get(f"/api/movies/{movie_id}", headers=h).json()["status"] == "ready"


def test_permanent_failure_marks_movie_failed_and_refunds(client, paid_video, monkeypatch):
    paid_video.fail_times = 10**6  # provider never recovers
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "max_job_retries", 1)
    acct, movie_id = _ready_demo_project(client)
    h = acct["headers"]
    est = client.get(f"/api/movies/{movie_id}/production/estimate", headers=h).json()
    client.post(f"/api/movies/{movie_id}/production", headers=h,
                json={"confirm_token": est["confirm_token"], "accept_cost": True})
    run_jobs()
    m = client.get(f"/api/movies/{movie_id}", headers=h).json()
    assert m["status"] == "failed" and m["error_message"]
    assert m["render"] is None or m["render"]["status"] != "verified"  # never "completed" without a file
    assert client.get("/api/me", headers=h).json()["credits_balance"] == 500  # everything refunded
    assert [x["id"] for x in client.get("/api/movies?status=failed", headers=h).json()] == [movie_id]
    # the provider recovers → retry reuses finished assets and completes
    paid_video.fail_times = 0
    assert client.post(f"/api/movies/{movie_id}/production/retry", headers=h).status_code == 202
    run_jobs()
    assert client.get(f"/api/movies/{movie_id}", headers=h).json()["status"] == "completed"


def test_cancel_production(client):
    acct, movie_id = _ready_demo_project(client)
    h = acct["headers"]
    est = client.get(f"/api/movies/{movie_id}/production/estimate", headers=h).json()
    client.post(f"/api/movies/{movie_id}/production", headers=h,
                json={"confirm_token": est["confirm_token"], "accept_cost": True})
    r = client.post(f"/api/movies/{movie_id}/production/cancel", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    run_jobs()
    assert client.get(f"/api/movies/{movie_id}", headers=h).json()["status"] == "cancelled"


def test_admin_dashboard(client):
    admin = signup(client, "admin@example.com")
    assert admin["user"]["role"] == "admin"
    h = admin["headers"]
    ov = client.get("/api/admin/overview", headers=h).json()
    for k in ("users", "books", "movies", "active_jobs", "failed_jobs", "estimated_cost_cents", "storage_bytes",
              "usage", "provider_performance"):
        assert k in ov
    assert isinstance(client.get("/api/admin/jobs?status=FAILED", headers=h).json(), list)
    users = client.get("/api/admin/users", headers=h).json()
    target = next(u for u in users if u["email"] != "admin@example.com")
    r = client.post(f"/api/admin/users/{target['id']}/credits", headers=h, json={"amount": 250, "reason": "promo"})
    assert r.status_code == 200


def test_copyright_report_and_takedown(client):
    owner = signup(client)
    r = client.post("/api/demo/project", headers=owner["headers"]).json()
    rep = client.post("/api/copyright/reports", json={
        "reporter_name": "Rights Holder", "reporter_email": "legal@publisher.example", "work_title": "Some Book",
        "content_reference": r["movie"]["id"], "description": "This adaptation uses my copyrighted work.",
        "sworn_statement": True})
    assert rep.status_code == 201
    admin = signup(client, "admin@example.com") if False else None  # admin already exists in other test
    login = client.post("/api/auth/signup", json={"email": "admin2@example.com", "password": "s3cret-pass"}).json()
    assert login["user"]["role"] == "user"  # only ADMIN_EMAILS become admins
    assert client.get("/api/admin/copyright-reports",
                      headers={"Authorization": f"Bearer {login['access_token']}"}).status_code == 403
    del admin


def test_corrupt_provider_output_is_never_marked_produced(client, paid_video, monkeypatch):
    """A provider that 'succeeds' but returns an unreadable file: nothing is stored or billed, the scene is not
    marked produced and the movie never reaches 'completed'."""
    paid_video.fail_times = 0
    orig = FlakyPaidVideo.generate

    def corrupt(self, **kw):
        res = orig(self, **kw)
        res.path.write_bytes(b"\x00\x00\x00\x18ftypmp42 truncated")
        return res

    monkeypatch.setattr(FlakyPaidVideo, "generate", corrupt)
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "max_job_retries", 1)
    acct, movie_id = _ready_demo_project(client)
    h = acct["headers"]
    est = client.get(f"/api/movies/{movie_id}/production/estimate", headers=h).json()
    client.post(f"/api/movies/{movie_id}/production", headers=h,
                json={"confirm_token": est["confirm_token"], "accept_cost": True})
    run_jobs()
    m = client.get(f"/api/movies/{movie_id}", headers=h).json()
    assert m["status"] == "failed"
    with SessionLocal() as db:
        mid = uuid.UUID(movie_id)
        assert db.scalar(select(func.count()).select_from(GeneratedAsset).where(
            GeneratedAsset.movie_id == mid, GeneratedAsset.asset_type == "video_clip")) == 0
        # no successful (billable) usage is recorded for an output that failed verification...
        assert db.scalar(select(func.count()).select_from(UsageRecord).where(
            UsageRecord.movie_id == mid, UsageRecord.provider == "fakepaid", UsageRecord.success.is_(True))) == 0
        # ...but every failed attempt is recorded, at zero cost, against the provider that produced it
        failed = db.scalars(select(UsageRecord).where(UsageRecord.movie_id == mid,
                                                      UsageRecord.success.is_(False))).all()
        assert failed and all(r.provider == "fakepaid" and r.cost_cents == 0 for r in failed)
    sp = client.get(f"/api/movies/{movie_id}/screenplay", headers=h).json()["screenplay"]
    assert all(s["status"] != "produced" for s in sp["scenes"])
    usage = client.get(f"/api/movies/{movie_id}/usage", headers=h).json()
    assert usage["failures"]["failed_jobs"] >= 1 and usage["scenes"]["produced"] == 0
    assert usage["credits"]["consumed"] == 0  # the hold was refunded in full


def test_usage_breakdown_after_paid_production(client, paid_video):
    acct, movie_id = _ready_demo_project(client)
    h = acct["headers"]
    est = client.get(f"/api/movies/{movie_id}/production/estimate", headers=h).json()
    client.post(f"/api/movies/{movie_id}/production", headers=h,
                json={"confirm_token": est["confirm_token"], "accept_cost": True})
    run_jobs()
    u = client.get(f"/api/movies/{movie_id}/usage", headers=h).json()
    assert u["scenes"]["produced"] == u["scenes"]["total"] == 8
    video = next(x for x in u["api_usage"] if x["provider"] == "fakepaid" and x["operation"] == "video_clip")
    assert video["calls"] >= 8 and video["cost_cents"] > 0 and video["simulated_calls"] == 0
    assert u["cost"]["actual_cents"] == u["credits"]["consumed"] > 0
    clips = next(a for a in u["assets"] if a["asset_type"] == "video_clip")
    assert clips["real"] >= 8 and clips["demo"] == 0
    voices = next(a for a in u["assets"] if a["asset_type"] == "voice")
    assert voices["demo"] > 0 and voices["real"] == 0
    assert u["failures"]["retries"] >= 1  # the first video call failed transiently and was retried
    other = signup(client)
    assert client.get(f"/api/movies/{movie_id}/usage", headers=other["headers"]).status_code == 404
