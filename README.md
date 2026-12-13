# Book2Cinema

**Your imagination deserves a screen.**

Book2Cinema turns a book you have the rights to adapt into a short film. Upload a PDF, EPUB or DOCX and Book2Cinema will:

1. read every chapter;
2. analyse the story;
3. build a character bible with reference portraits;
4. take your direction on style, faithfulness, format, narration and subtitles;
5. write a screenplay whose scenes cite their source chapters;
6. storyboard every shot;
7. after you approve the storyboard and an itemised cost, produce video, voices, music and sound effects;
8. assemble a verified 3–5 minute MP4 with subtitles, ready to watch or download.

| | |
|---|---|
| Frontend | Next.js 16 (App Router) · React 19 · TypeScript · Tailwind CSS 4 |
| Backend | Python 3.13 · FastAPI · SQLAlchemy 2 · durable Postgres job queue + worker |
| Data | Supabase Postgres (RLS), Auth and Storage (private bucket, signed URLs) |
| AI | Anthropic Claude (story analysis, screenplay, storyboard, continuity) · Replicate (images, image-to-video) · ElevenLabs (voices, music, SFX), each behind a provider interface |
| Media | FFmpeg: per-scene compositing, crossfades, music ducking, burned or side-car subtitles, poster, ffprobe and full-decode verification |

## Quick start (local, no accounts or API keys needed)

Requirements: Python 3.11 or newer, Node 22, `ffmpeg` (with libass), `espeak-ng`, DejaVu fonts.

Start the backend:

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
cd backend && RUN_WORKER_IN_API=true ADMIN_EMAILS=you@example.com .venv/bin/uvicorn app.main:app --port 8000
```

Start the frontend in another terminal:

```bash
cd frontend && npm install && npm run dev
```

Open http://localhost:3000, create an account, and click **Demo project** on the dashboard.

With no keys configured, every generation stage runs in a **clearly identified demo mode**:
- A banner names the simulated stages.
- Story analysis is heuristic, or curated for the bundled public-domain story, and labelled "Non-AI analysis".
- Images and video are watermarked "DEMO PLACEHOLDER · NOT AI-GENERATED".
- Voices come from offline espeak-ng.
- The finished film is labelled as a demo render.

Add `ANTHROPIC_API_KEY`, `REPLICATE_API_TOKEN` and/or `ELEVENLABS_API_KEY` to `backend/.env` (see `.env.example`) to switch those stages to real AI generation. Keys stay on the server; the frontend never sees them.

For production, run the worker as its own process (`python -m app.worker`) with `RUN_WORKER_IN_API=false`.

## Safeguards built in

- **Rights.** Every upload requires a rights basis and an explicit declaration ("owning a copy is not adaptation rights"), which is recorded. A public copyright-report form and an admin takedown flow exist.
- **No accidental spend.** Nothing expensive runs before the screenplay and every storyboard are approved and the user accepts an itemised estimate. The confirmation token is bound to the exact storyboard versions. Credits are held up front and unused credits refunded automatically, including after failures and cancellations.
- **Honest output.** A movie is marked completed only after the MP4 is probed and fully decoded. Simulated assets carry `is_simulated` throughout the database, the API and the UI.
- **Privacy.** Every row is owned by a user (RLS plus API checks; other users get 404). Storage is private with short-lived signed URLs. Movies are never published. Logs carry IDs, never book text.
- **Reliability.** Jobs live in Postgres (`FOR UPDATE SKIP LOCKED`), with heartbeats, a stale-job reaper, exponential-backoff retries and idempotency keys on jobs, assets, usage and ledger entries.

## Documentation

| Document | Contents |
|---|---|
| [PROJECT_PLAN.md](PROJECT_PLAN.md) | Scope, phases, acceptance checklist, phase log |
| [TECHNICAL_ARCHITECTURE.md](TECHNICAL_ARCHITECTURE.md) | Architecture, pipeline, providers, security, costs |
| [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | Every endpoint |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | Tables, RLS, storage policies |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Supabase, Render (API and worker), Netlify or Vercel |
| [TESTING.md](TESTING.md) | Test suites and how to run them |
| [PHASE_2_AUDIT.md](PHASE_2_AUDIT.md) | What is functional, partial, demo or missing, and why |
| [PHASE_3_PLAN.md](PHASE_3_PLAN.md) | Phase 3 integration plan and its status |
| [PROVIDERS.md](PROVIDERS.md) | Each AI integration, its request format, and how to verify keys |
| [.env.example](.env.example) · [frontend/.env.example](frontend/.env.example) | Configuration |

## Repository layout

```
backend/            FastAPI app (app/), worker, tests, Dockerfile, requirements
frontend/           Next.js app (src/app, src/components, src/lib), unit tests, e2e journey
supabase/           migrations/ (schema + RLS + storage) and local/ (shim for plain Postgres)
samples/            The bundled public-domain story as PDF, EPUB and DOCX
render.yaml         Render blueprint (API + worker)
netlify.toml        Netlify build for the frontend
```

## Status

**Phase 3 (real AI integration) — code complete, not yet run against the real providers.** No Anthropic,
Replicate or ElevenLabs keys were available in the build environment, so every result below comes from
demo providers, fakes that report themselves as real, and mocked HTTP. Full AI functionality is **not
claimed** until `backend/scripts/real_run.py` has passed with real keys (see PHASE_3_PLAN.md).

| Check | Result (13 December 2026) |
|---|---|
| Backend test suite (SQLite) | 54 passed, 1 skipped (the Postgres-only queue test) |
| Phase 3 tests (`tests/test_phase3.py`) | AI-only mode refuses missing keys and never builds demo adapters; demo mode ignores keys; Replicate retry resumes the paid prediction (no second POST); prediction ids persist on the job row; ElevenLabs alignment → word cues; FFmpeg render with word-timed subtitles; paid flow with fake real image + video → approved references only, AI key-art poster 800×1200 and thumbnail 640×360, "mixed" kind, admin real/demo/failed split and real-call success rate; kind flips to `ai_completed` / `demo_completed` / `partially_completed` / `failed` from the recorded facts |
| Frontend | `tsc`, ESLint and `next build` clean; 20 Vitest tests pass |
| Browser journey: demo project (`npm run test:e2e`) | Passed: verified 3:20 1280×720 MP4, cross-user isolation |
| Browser journey: unseen public-domain story (`npm run test:e2e:story`) | Passed: *Robert of Sicily* → verified 4:02 MP4 → data persists after sign-out/in; dashboard shows "Demo completed" |
| `scripts/real_run.py` | Without keys: refuses to start. With `--allow-demo`: Upload → Analyse → Characters → Screenplay → Storyboard → Produce → Render → download, 67 s H.264/AAC MP4, reported "Demo completed", exit 5 (not an AI production) |
| Provider check (`scripts/check_providers.py`) | Runs; reports all three providers "not set" here |

**Not verified here:**
- Any real provider call (Claude, Replicate, ElevenLabs). The ElevenLabs request and response formats, including `/with-timestamps`, were checked against the official SDK source; the Replicate model input names could not be checked from this environment (see PROVIDERS.md).
- Supabase Auth and Storage against a real project, the Docker image build, and deployment.

**Known limitations:**
- Payments are not integrated; admins grant credits.
- Replicate and ElevenLabs costs are estimates from list prices (their APIs return no per-request price); Claude costs come from the tokens it reports.
- Local auth mode has no mailer; reset links are shown only outside production.
- The rate limiter is per process.

**To go live you need:**
- `ANTHROPIC_API_KEY`, `REPLICATE_API_TOKEN` and `ELEVENLABS_API_KEY` (set `PRODUCTION_MODE=ai` so a missing key stops start-up instead of falling back to demo).
- A Supabase project (URL, anon key, service-role key, database URL, plus the JWT secret if it is a legacy HS256 project).
- Render and Netlify (or Vercel) accounts.

See DEPLOYMENT.md.
