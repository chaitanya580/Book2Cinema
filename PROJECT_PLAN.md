# Book2Cinema — Project Plan

> *Your imagination deserves a screen.*

This plan records the scope, the build order and the status of each phase. Each phase ends with a test pass, a docs update and a git commit.

## 0. Environment inspection (done)

| Item | Finding |
|---|---|
| Repository | Empty workspace. No existing code to keep or reuse. A new monorepo was created at `book2cinema/` |
| Node / npm | v22 / v10 — Next.js frontend |
| Python | 3.13 — FastAPI backend and worker |
| FFmpeg / ffprobe | 6.1 — used for real movie assembly |
| PostgreSQL | 16 (local server binaries) — used to check the Supabase migrations and to run Postgres integration tests |
| Redis | Installed but **not used**. The job queue is backed by Postgres (see the architecture doc) |
| Chromium + Playwright | Pre-installed — end-to-end browser tests |
| espeak-ng | Installed for *demo-mode* offline narration only |
| Paid AI credentials | **None present.** Anthropic, Replicate and ElevenLabs keys are not set, so the app runs in labelled demo mode |
| Supabase project | **Not provisioned.** The app ships with a local auth/storage adapter that mirrors the Supabase contract. Setting the Supabase env vars switches to it |

## 1. Scope (MVP)

A complete, working journey: register → upload a PDF/EPUB/DOCX → real text extraction → story analysis → character bible and reference images → customization → screenplay → storyboard → explicit, cost-estimated production confirmation → background jobs per scene (video, voice, music, SFX, subtitles) → FFmpeg assembly → verified MP4 → theatre playback and download. Projects persist across logins.

Out of scope for the MVP, but designed for: full-length feature films (the hierarchical pipeline already chunks by chapter), payments (credits exist, there is no Stripe checkout), public sharing (movies are private only), and team workspaces.

## 2. Phases

| Phase | Contents | Status |
|---|---|---|
| 1. Foundation | Monorepo, docs, SQL migrations + RLS, FastAPI skeleton, auth (Supabase or local), storage, upload with validation, landing page, app shell, dashboard | ✅ |
| 2. Story intelligence | PDF/EPUB/DOCX extraction, chapter detection, hierarchical analysis (Claude or heuristic), character bible, editing and approval | ✅ |
| 3. Pre-production | Customization studio, screenplay (structured JSON, validated), continuity check, character references, storyboards, approval workflow | ✅ |
| 4. Production | Provider adapters (Claude, Replicate image/video, ElevenLabs voice/SFX/music, demo providers), Postgres job queue, worker, retries, idempotency | ✅ |
| 5. Rendering | FFmpeg assembly, subtitles (SRT/VTT), poster/thumbnail, ffprobe verification, theatre page | ✅ |
| 6. Commercial readiness | Cost estimates, credits ledger, usage tracking, limits, admin dashboard, copyright declaration and takedown, rate limiting, tests, deployment config | ✅ |

See the per-phase log at the end of this file for what was built and tested in each phase.

## 3. Acceptance checklist

| # | Criterion | How it is met |
|---|---|---|
| 1 | Register | `/signup` (Supabase Auth, or the local adapter) |
| 2 | Upload a supported book | `/new` drag-and-drop, server validation of magic bytes and structure |
| 3 | Extract the actual text | `app/services/extraction.py` (pypdf / ebooklib / python-docx) → `book_chapters` |
| 4 | AI analyses the story | `analyze_story` job → Claude (or the labelled heuristic analyzer in demo mode) |
| 5 | Character profiles | `characters` table, character studio |
| 6 | Approve characters | `POST /characters/{id}/approve` |
| 7 | Customize | Customization studio → `movies.settings` |
| 8 | Screenplay generated | `generate_screenplay` job |
| 9 | Review screenplay | Screenplay page, edit and approve |
| 10 | Storyboard generated | `generate_storyboard` job |
| 11 | Approve storyboard | Per-scene approve, edit and regenerate |
| 12 | Video/audio via providers | `produce_scene` jobs through the provider adapters (demo providers are labelled `is_simulated`) |
| 13 | Jobs track progress | `generation_jobs` + production page polling |
| 14 | FFmpeg combines | `assemble_movie` job |
| 15 | Valid MP4 | ffprobe verification before `completed` |
| 16 | Play and download | Theatre page, signed URLs |
| 17 | Persists across logins | All state lives in Postgres and storage, keyed by user |

## 4. Phase log

Filled in as each phase completes; the final summary is in `README.md#status`.

| Phase | Built | Tested |
|---|---|---|
| 1. Foundation | Monorepo; SQL migrations (16 tables, RLS, private bucket); FastAPI app with Supabase or local auth, profiles and welcome credits via the ledger; local and Supabase storage with signed URLs; upload validation (magic bytes, zip-bomb guard, size, rights declaration); landing page, auth pages, app shell, dashboard with filters | Migrations on PG16; RLS isolation; auth, upload and validation tests; browser sign-up and upload |
| 2. Story intelligence | PDF/EPUB/DOCX extraction with PDF paragraph rebuilding; chapter detection; hierarchical Claude analysis (map → reduce) with strict JSON schemas and a repair retry; labelled heuristic analyzer; curated analysis for the bundled public-domain demo; editable analysis and character studio | Extraction tests for all three formats; e2e analysis approval in the browser |
| 3. Pre-production | Customization studio (6 styles, 3 adaptation modes, language, aspect, narration, dialogue, subtitles, ending, runtime); screenplay with source chapters; continuity rules plus LLM review; character reference portraits; storyboard with per-scene edit, regenerate (limited) and approve | Workflow tests; browser journey through every approval gate |
| 4. Production | Provider registry (Claude, Replicate image/video, ElevenLabs voice/music/SFX, and demo providers marked `is_simulated`); durable Postgres queue with SKIP LOCKED, heartbeat, reaper, backoff retries, idempotency; production fan-out per scene; cost estimate bound to a confirm token; credit hold and refund | Retry and idempotency tests with a flaky paid provider (no double charge); Postgres concurrency test; mocked-HTTP adapter tests |
| 5. Rendering | FFmpeg scene renders, crossfades, ducked score, burned or side-car subtitles (SRT/VTT), title and end cards (end card discloses demo media), poster and thumbnail, ffprobe plus full-decode verification before `completed`; production progress page and theatre with download | e2e produces and verifies a 3:20 MP4; the browser plays and seeks it |
| 6. Commercial readiness | Usage tracking, admin dashboard (overview, jobs, users and credits, copyright takedown), public copyright form, privacy and terms pages, rate limits, Dockerfile, Render blueprint, Netlify config, env examples, docs, Vitest and Playwright suites | Full backend suite, frontend unit tests, build, browser journey including cross-user isolation |
