# Book2Cinema — Technical Architecture

## 1. Overview

```
┌──────────────────────┐     HTTPS + Bearer JWT      ┌──────────────────────────┐
│  Next.js (Netlify/   │ ──────────────────────────▶ │  FastAPI API (Render)    │
│  Vercel)             │                             │  - auth verification     │
│  - marketing site    │ ◀── signed media URLs ───── │  - ownership checks      │
│  - app studios       │                             │  - enqueue jobs          │
│  - Supabase Auth JS  │                             └────────────┬─────────────┘
└──────────┬───────────┘                                          │ SQL
           │ auth only                                            ▼
           ▼                                         ┌──────────────────────────┐
┌──────────────────────┐                             │ Supabase Postgres        │
│ Supabase Auth        │                             │  tables + RLS            │
└──────────────────────┘                             │  generation_jobs = queue │
                                                     └────────────┬─────────────┘
                                                                  │ SKIP LOCKED claim
┌──────────────────────┐   private objects           ┌────────────▼─────────────┐
│ Supabase Storage     │ ◀─────────────────────────▶ │ Worker (Render worker)   │
│ bucket: book2cinema  │                             │  pipeline stages         │
└──────────────────────┘                             │  provider adapters       │
                                                     │  FFmpeg assembly         │
                                                     └──────────────────────────┘
                                                       │ Claude │ Replicate │ ElevenLabs
```

* **Frontend** (`frontend/`): Next.js App Router, React, TypeScript, Tailwind. It never holds provider keys. It talks only to the backend, plus Supabase Auth when that mode is enabled.
* **API** (`backend/app/main.py`): FastAPI. Every route under `/api` except auth and public endpoints needs a verified JWT. Every query is scoped by `user_id`.
* **Worker** (`backend/app/worker.py`): a separate process that claims jobs from Postgres, runs the pipeline stages and writes assets to storage.
* **Database**: Supabase Postgres. Migrations live in `supabase/migrations/` and include RLS policies. The backend connects with a server-side role and enforces ownership in code. RLS is defense-in-depth for any direct client access.

## 2. Why a Postgres-backed job queue

The jobs must survive restarts, must not depend on in-memory state, and must be visible to users and admins. The `generation_jobs` table is both the **queue** and the **audit log**:

* Claim: `SELECT … FOR UPDATE SKIP LOCKED` inside a transaction. This is safe with many workers.
* Heartbeat: `locked_at` is refreshed whenever progress is reported. A reaper returns stale `PROCESSING` jobs to `PENDING`, which covers crashed workers.
* Retries: `TransientProviderError` → `retry_count += 1`, exponential backoff via `run_after`, up to `max_retries`. `PermanentProviderError` → `FAILED` with an error message.
* Idempotency: a unique `idempotency_key` on jobs, assets, usage records and credit transactions. A retried job reuses assets it already produced, so it is never billed twice.
* Dependencies: `assemble_movie` re-queues itself (`run_after`) until all of its child scene jobs have finished. If a child has failed, the movie is marked failed.

This removes Redis as an extra moving part on Render and Supabase. The queue interface (`app/jobs/queue.py`) is small, so swapping in Redis/RQ or Render Workflows later is contained.

For local development, `RUN_WORKER_IN_API=true` starts the same worker loop in a thread of the API process. It is still the same durable Postgres/SQLite queue. In production, run the dedicated worker.

## 3. Provider abstraction

`app/providers/` holds one interface per capability, and each adapter implements configuration, the client, input validation, timeouts, retries with transient/permanent error classification, usage reporting and logging.

| Capability | Interface | Real adapter | Demo adapter (labelled `is_simulated`) |
|---|---|---|---|
| Story LLM | `LLMProvider.generate_json(schema, …)` | `AnthropicLLM`: Claude, structured outputs (`output_config.format` JSON schema) + Pydantic validation | `HeuristicLLM`: deterministic, non-AI text heuristics |
| Image | `ImageProvider.generate(prompt, refs, …)` | `ReplicateImage` (configurable model, reference images passed as inputs) | `DemoImage`: Pillow-drawn placeholder frames, watermarked "DEMO" |
| Video | `VideoProvider.generate(prompt, start_image, refs, duration)` | `ReplicateVideo` (image-to-video model, storyboard frame as the first frame) | `DemoVideo`: FFmpeg Ken Burns motion over the frame |
| Voice | `VoiceProvider.synthesize(text, voice)` | `ElevenLabsVoice` | `DemoVoice`: espeak-ng offline TTS, or silence if it is not installed |
| Music | `MusicProvider.compose(prompt, seconds)` | `ElevenLabsMusic` | `DemoMusic`: FFmpeg-synthesized ambient pad |
| SFX | `SFXProvider.generate(prompt, seconds)` | `ElevenLabsSFX` | `DemoSFX`: FFmpeg filtered noise ambience |

`app/providers/registry.py` picks the real adapter when its credentials exist, otherwise the demo adapter. The UI shows a per-stage provider badge (`/api/system/status`). Simulated assets are stored with `is_simulated=true`, and the theatre page states which parts were simulated.

## 4. Story intelligence (hierarchical)

```
file ─▶ extraction ─▶ chapter detection ─▶ per-chapter summary + entities (map)
                                             │
                                             ▼
                         global story memory (reduce): plot, timeline, ending,
                         character bible (merged across chapters), relationships
                                             │
                                             ▼
          screenplay: scene plan from the global memory → each scene written with
          relevant chapter text + character bible + previous scene summary
                                             │
                                             ▼
                continuity check per scene (characters exist, locations
                consistent, no invented major events unless creative mode)
```

* Large books are never sent whole. Chapters longer than `CHUNK_WORDS` are split into chunks.
* Every LLM step has a Pydantic schema (`app/schemas/story.py`). The JSON is validated, and on a validation failure it is retried once with the error fed back.
* Continuity checking (`app/services/continuity.py`) is deterministic: it validates character names against the bible and locations against the analysis. With an LLM configured, it adds a model review of each scene against the source chapters.

## 5. Production pipeline

`produce_movie` (one per confirmed production) runs these stages:

1. Validate that the screenplay and storyboard are approved, and validate the credit hold.
2. Enqueue a `produce_scene` job per scene. Each one generates the scene image (using the character reference images), the video clip (with the start frame, the style and the previous scene context), the dialogue and narration voices, and the scene SFX.
3. Enqueue `generate_music` (one score bed per movie).
4. Enqueue `assemble_movie`. It waits for its dependencies, then: validates that every clip exists, normalizes clips to the target resolution and fps, muxes voice under the picture, mixes music and SFX with ducking, applies crossfade transitions, generates SRT/VTT subtitles (soft subtitle track, plus burned-in captions when configured), creates the poster and thumbnail, runs **ffprobe verification** (video stream present, duration within tolerance, decodable), and only then sets `movies.status = completed`.

## 6. Security

* JWT verification (Supabase JWKS/HS256, or the local HS256 adapter). The role comes from `profiles.role`, never from client input.
* Ownership checks on every resource, plus RLS in the database.
* Private storage. Media is served through short-lived signed URLs (Supabase signed URLs, or HMAC-signed local URLs).
* Upload validation: extension allowlist, magic-byte check, zip structure check for EPUB/DOCX, a size limit (`MAX_UPLOAD_MB`), a page and word limit, filename sanitization, and server-generated storage keys.
* Rate limiting per user and IP on upload, auth and generation endpoints.
* Copyright declaration is required before processing (stored on `books.rights_declaration`). There is a public takedown form (`copyright_reports`), and admins can disable content.
* Logging records IDs and counts, never book text.
* Secrets come only from environment variables. `.env.example` documents them.

## 7. Cost management

`app/services/costs.py` holds a pricing table per provider and operation (in cents; edit it to match your contracts). Before production, the estimate is shown per scene and per movie. The user must confirm with the estimate's hash (`confirm_token`), which prevents confirming a stale estimate. Credits are held at confirmation and settled to actual usage at completion, with the difference refunded. Retry and generation limits come from env (`MAX_SCENES`, `MAX_JOB_RETRIES`, `MAX_REGENERATIONS_PER_SCENE`). Demo providers cost 0.

## 8. Directory layout

```
backend/app/
  api/          FastAPI routers (auth, books, analysis, characters, movies, screenplay,
                storyboard, production, media, admin, copyright, system)
  core/         config, security (JWT), rate limiting, logging
  db/           SQLAlchemy models, session
  schemas/      Pydantic API + LLM schemas
  services/     extraction, chapters, analysis, screenplay, storyboard, continuity,
                costs, credits, assembly (ffmpeg), subtitles, demo project seeding
  providers/    llm/, image/, video/, audio/ adapters + registry
  jobs/         queue, handlers, pipeline
  storage/      local + supabase backends
  worker.py     worker entrypoint
frontend/src/
  app/          routes (marketing, auth, app studios, admin, theatre)
  components/   UI kit + feature components
  lib/          api client, auth abstraction, types
supabase/migrations/   SQL schema + RLS + storage bucket policies
```
