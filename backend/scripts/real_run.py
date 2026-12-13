"""End-to-end run with REAL providers, through the public API, with a hard spending cap.

    cd backend
    python scripts/real_run.py --api http://localhost:8000 --book ../samples/robert_of_sicily.pdf \
        --email you@example.com --password '...' --runtime 60 --max-cost-usd 15 --yes

Upload → Analyse → Characters (portraits) → Screenplay → Storyboard → Produce → Render → verify.

* Refuses to start unless every pipeline stage reports a real provider (``/api/system/status``), unless
  ``--allow-demo`` is given (then the result can only be "mixed" or "demo", and says so).
* Prints the cost estimate and stops before any paid video/voice/music generation unless ``--yes`` is given
  and the estimate is below ``--max-cost-usd``. Analysis, screenplay, storyboards and portraits are
  cheaper steps that run before the estimate exists; their cost is reported at the end.
* Exit code 0 only when the movie's production kind is ``ai_completed`` and the downloaded MP4 probes as
  a valid H.264/AAC file of the reported duration.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx

DONE, FAILED = "COMPLETED", ("FAILED", "CANCELLED")


class Run:
    def __init__(self, api: str, timeout: float) -> None:
        self.http = httpx.Client(base_url=api.rstrip("/"), timeout=60)
        self.timeout = timeout

    def call(self, method: str, path: str, **kw) -> dict:
        r = self.http.request(method, f"/api{path}", **kw)
        if r.status_code >= 300:
            raise SystemExit(f"{method} {path} → HTTP {r.status_code}: {r.text[:500]}")
        return r.json() if r.content else {}

    def wait_job(self, job: dict, what: str) -> dict:
        started = time.monotonic()
        last = ""
        while True:
            j = self.call("GET", f"/jobs/{job['id']}")
            msg = f"  {what}: {j['status'].lower()} {j['progress']}% {j.get('message') or ''}"
            if msg != last:
                print(msg, flush=True)
                last = msg
            if j["status"] == DONE:
                return j
            if j["status"] in FAILED:
                raise SystemExit(f"{what} failed: {j.get('error_message')}")
            if time.monotonic() - started > self.timeout:
                raise SystemExit(f"{what} did not finish within {self.timeout:.0f}s")
            time.sleep(3)

    def wait_book_jobs(self, book_id: str) -> None:
        started = time.monotonic()
        while True:
            jobs = self.call("GET", f"/books/{book_id}")["jobs"]
            bad = [j for j in jobs if j["status"] in FAILED]
            if bad:
                raise SystemExit(f"{bad[0]['job_type']} failed: {bad[0].get('error_message')}")
            if jobs and all(j["status"] == DONE for j in jobs):
                return
            print("  " + "; ".join(f"{j['job_type']} {j['progress']}%" for j in jobs if j["status"] != DONE),
                  flush=True)
            if time.monotonic() - started > self.timeout:
                raise SystemExit("book processing timed out")
            time.sleep(5)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--book", required=True, type=Path)
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--signup", action="store_true", help="create the account first")
    ap.add_argument("--rights-basis", default="public_domain",
                    choices=["public_domain", "original_work", "licensed", "other_authorized"])
    ap.add_argument("--runtime", type=int, default=60, help="target runtime in seconds (60 is the minimum and the cheapest)")
    ap.add_argument("--style", default="cinematic_live_action")
    ap.add_argument("--max-cost-usd", type=float, required=True, help="hard cap for the production estimate")
    ap.add_argument("--yes", action="store_true", help="confirm paid production if under the cap")
    ap.add_argument("--allow-demo", action="store_true", help="run even if some stages use demo providers")
    ap.add_argument("--timeout", type=float, default=3600, help="per-step timeout in seconds")
    ap.add_argument("--out", type=Path, default=Path("real_run_movie.mp4"))
    a = ap.parse_args()

    run = Run(a.api, a.timeout)
    status = run.call("GET", "/system/status")["providers"]
    demo_stages = [k for k, v in status["stages"].items() if v["simulated"]]
    print("Providers:", json.dumps({k: f"{v['provider']} · {v.get('model')}" for k, v in status["stages"].items()},
                                   indent=2))
    if demo_stages and not a.allow_demo:
        print(f"Refusing to run: these stages would use demo providers: {', '.join(demo_stages)}. "
              "Set their API keys (see PROVIDERS.md) or pass --allow-demo.")
        return 2

    # account
    if a.signup:
        run.call("POST", "/auth/signup", json={"email": a.email, "password": a.password, "display_name": "Real run"})
    tok = run.call("POST", "/auth/login", json={"email": a.email, "password": a.password})["access_token"]
    run.http.headers["Authorization"] = f"Bearer {tok}"

    # 1. upload + analysis
    print(f"1/7 Uploading {a.book.name}")
    with a.book.open("rb") as f:
        up = run.call("POST", "/books", files={"file": (a.book.name, f)},
                      data={"rights_basis": a.rights_basis, "rights_confirmed": "true"})
    book_id, movie_id = up["book"]["id"], up["movie"]["id"]
    run.wait_book_jobs(book_id)
    an = run.call("GET", f"/books/{book_id}/analysis")["analysis"]
    print(f"   analysed by {an['provider']}{' (DEMO)' if an['is_simulated'] else ''}: "
          f"“{an['data'].get('title')}” — {len(an['data'].get('characters', []))} characters")
    print(f"   ending: {str(an['data'].get('ending'))[:300]}")
    run.call("POST", f"/analyses/{an['id']}/approve")

    # 2. characters: one portrait each for main characters, then approve everyone
    print("2/7 Character portraits")
    chars = run.call("GET", f"/books/{book_id}/characters")["characters"]
    for c in chars:
        if c.get("importance") == "main":
            run.wait_job(run.call("POST", f"/characters/{c['id']}/images", json={"style": a.style}),
                         f"portrait {c['name']}")
    for c in chars:
        run.call("POST", f"/characters/{c['id']}/approve")

    # 3. settings + screenplay
    print("3/7 Screenplay")
    settings = run.call("GET", f"/movies/{movie_id}")["settings"]
    settings.update(target_runtime_sec=a.runtime, visual_style=a.style)
    keep = ("visual_style", "adaptation_mode", "language", "aspect_ratio", "narration", "dialogue", "subtitles",
            "preferred_ending", "target_runtime_sec", "narrator_voice")
    run.call("PATCH", f"/movies/{movie_id}", json={"settings": {k: v for k, v in settings.items() if k in keep}})
    run.wait_job(run.call("POST", f"/movies/{movie_id}/screenplay/generate"), "screenplay")
    sp = run.call("GET", f"/movies/{movie_id}/screenplay")["screenplay"]
    print(f"   {len(sp['scenes'])} scenes by {sp['provider']}")
    run.call("POST", f"/movies/{movie_id}/screenplay/approve")

    # 4. storyboard
    print("4/7 Storyboard")
    run.wait_job(run.call("POST", f"/movies/{movie_id}/storyboard/generate"), "storyboard")
    run.call("POST", f"/movies/{movie_id}/storyboard/approve-all")

    # 5. estimate + confirmation
    est = run.call("GET", f"/movies/{movie_id}/production/estimate")
    usd = est["estimate"]["total_cents"] / 100
    print(f"5/7 Production estimate: ${usd:.2f} ({json.dumps(est['estimate'].get('lines', ''))[:400]})")
    if usd > a.max_cost_usd:
        print(f"Stopping: estimate ${usd:.2f} is above --max-cost-usd {a.max_cost_usd:.2f}.")
        return 3
    if not a.yes:
        print("Stopping before paid production (pass --yes to confirm).")
        return 3
    if not est.get("can_afford"):
        print("Stopping: the account does not have enough credits (an admin can grant them on the Admin page).")
        return 3
    prod = run.call("POST", f"/movies/{movie_id}/production",
                    json={"confirm_token": est["confirm_token"], "accept_cost": True})
    print("6/7 Producing")
    started, last = time.monotonic(), ""
    while True:
        p = run.call("GET", f"/movies/{movie_id}/production")
        line = f"   {p['movie']['status']} {p.get('overall_progress')}%"
        if line != last:
            print(line, flush=True)
            last = line
        if p["movie"]["status"] in ("completed", "failed", "cancelled"):
            break
        if time.monotonic() - started > a.timeout * 3:
            print("Production timed out")
            return 4
        time.sleep(10)
    del prod

    # 7. watch: download + verify
    kind = run.call("GET", f"/movies/{movie_id}")["production_kind"]
    usage = run.call("GET", f"/movies/{movie_id}/usage")
    print("7/7 Result:", json.dumps({"production_kind": kind, "cost": usage.get("cost"),
                                    "failures": usage.get("failures", {}).get("failed_jobs")}, indent=2))
    if p["movie"]["status"] != "completed":
        print(f"Production did not complete: {p['movie'].get('error_message')}")
        return 4
    th = run.call("GET", f"/movies/{movie_id}/theatre")
    url = th["render"]["video_url"]
    with httpx.stream("GET", url if url.startswith("http") else a.api.rstrip("/") + url, timeout=600) as r:
        r.raise_for_status()
        with a.out.open("wb") as f:
            for chunk in r.iter_bytes():
                f.write(chunk)
    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                       "format=duration:stream=codec_name,codec_type", "-of", "json", str(a.out)],
                                      capture_output=True, text=True, check=True).stdout)
    codecs = {s["codec_type"]: s["codec_name"] for s in probe["streams"]}
    dur = float(probe["format"]["duration"])
    print(f"Downloaded {a.out} — {dur:.1f}s, {codecs}")
    ok = codecs.get("video") == "h264" and codecs.get("audio") == "aac" and \
        abs(dur - float(th["render"]["duration_sec"])) < 1.0
    if kind["kind"] != "ai_completed":
        print(f"NOT a full AI production: {kind['label']} ({json.dumps(kind)})")
        return 5
    return 0 if ok else 6


if __name__ == "__main__":
    sys.exit(main())
