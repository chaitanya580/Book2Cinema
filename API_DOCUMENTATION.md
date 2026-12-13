# API documentation

Base URL: `PUBLIC_API_URL` (default `http://localhost:8000`). FastAPI serves interactive docs at `/docs` and the OpenAPI schema at `/openapi.json`.

**Authentication.** Send `Authorization: Bearer <token>`.
- `AUTH_MODE=supabase`: the token is the Supabase session access token. It is verified via JWKS, or via `SUPABASE_JWT_SECRET` for HS256 projects.
- `AUTH_MODE=local`: the token comes from `/api/auth/login` or `/api/auth/signup`.

**Errors** are JSON: `{"detail": "Human readable message"}`.

| Status | Meaning |
|---|---|
| 400 | Invalid request |
| 401 | Not signed in |
| 402 | Not enough credits |
| 403 | Forbidden or account disabled |
| 404 | Not found, including resources owned by another user |
| 409 | Wrong workflow state (e.g. "Approve the storyboard first") |
| 413 | File too large |
| 415 | Unsupported file type |
| 422 | Validation error |
| 429 | Rate or regeneration limit reached |

**Asynchronous work** returns `202` with a job object. Poll `GET /api/jobs/{id}` or the resource's own endpoint. A job looks like:

```json
{"id": "…", "job_type": "generate_screenplay", "stage": "screenplay", "status": "PROCESSING",
 "progress": 40, "message": "Writing scene 3 of 8", "error_message": null, "retry_count": 0,
 "max_retries": 3, "book_id": "…", "movie_id": "…", "scene_id": null, "parent_job_id": null,
 "result": {}, "created_at": "…", "started_at": "…", "completed_at": null}
```

## System

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/api/health` | – | Liveness plus a database ping |
| GET | `/api/system/status` | – | Auth mode, storage backend, FFmpeg availability, limits, and per-stage provider status (`demo_mode`, `stages.{story,image,video,voice,music,sfx}.{provider,model,simulated,requires}`) |
| GET | `/api/media/local/{key}?exp&sig[&download]` | signature | Serves a private file in local-storage mode (HMAC-signed, expiring) |
| POST | `/api/copyright/reports` | – | File a takedown report: `{reporter_name, reporter_email, work_title, content_reference, description, sworn_statement: true}` |

## Auth and profile

The local-mode endpoints return 404 when `AUTH_MODE=supabase`, where supabase-js handles these flows.

| Method | Path | Body | Notes |
|---|---|---|---|
| POST | `/api/auth/signup` | `{email, password, display_name}` | Returns `{access_token, token_type, expires_at, user}`. Password: 8–128 characters, not only digits or only letters |
| POST | `/api/auth/login` | `{email, password}` | Same response |
| POST | `/api/auth/logout` | – | Revokes every outstanding local token (token version bump) |
| POST | `/api/auth/forgot-password` | `{email}` | Always 200. Outside production, also returns `dev_reset_url` because no mailer is wired in local mode |
| POST | `/api/auth/reset-password` | `{token, password}` | Single-use; tokens expire after 1 hour |
| GET | `/api/me` | – | Profile: `{id, email, display_name, role, credits_balance, created_at}` |
| PATCH | `/api/me` | `{display_name}` | |

## Books, analysis and characters

| Method | Path | Description |
|---|---|---|
| POST | `/api/books` | Multipart: `file` (PDF/EPUB/DOCX), `rights_basis` (`public_domain`/`original_work`/`licensed`/`other_authorized`), `rights_confirmed=true`, optional `title`. Validates magic bytes, structure and size, stores the file privately, creates the book and a draft movie, and queues `extract_book` → `analyze_story`. Returns `{book, movie}` |
| POST | `/api/demo/project` | Creates (or returns) the bundled public-domain demo project |
| GET | `/api/books` | The caller's books |
| GET | `/api/books/{id}` | Book with `chapters[]` (index, title, word_count, summary, preview) and `jobs[]` |
| GET | `/api/books/{id}/chapters/{index}` | Full chapter text |
| DELETE | `/api/books/{id}` | Deletes the book, its movies and all stored files (409 while in production) |
| GET | `/api/books/{id}/analysis` | `{book, analysis, job}`. `analysis.data` follows the `StoryAnalysisData` schema |
| PATCH | `/api/analyses/{id}` | Partial update (title, author, genre, logline, plot_summary, setting, tone, themes, ending, chapter_summaries, locations, timeline). Revalidated; an approved analysis returns to review |
| POST | `/api/analyses/{id}/approve` | |
| POST | `/api/books/{id}/reanalyze` | 202. Writes a new analysis version |
| GET | `/api/books/{id}/characters` | `{characters[], active_jobs[]}`. Each character includes `references[]` with signed image URLs |
| POST | `/api/books/{id}/characters` | Add a character (`name` required) |
| PATCH | `/api/characters/{id}` | Edit fields; resets approval |
| DELETE | `/api/characters/{id}` | |
| POST | `/api/characters/{id}/approve` | |
| POST | `/api/characters/{id}/images` | 202. Generates a reference portrait `{style?}`. Limited per character |
| POST | `/api/characters/{id}/references/{ref_id}/primary` | Choose the primary reference |

## Movies: customization, screenplay and storyboard

| Method | Path | Description |
|---|---|---|
| GET | `/api/movies?status=all\|processing\|completed\|failed\|draft` | Dashboard list with `book`, `active_job` and `thumbnail_url` |
| GET | `/api/movies/{id}` | Movie plus project state: `steps` (upload/analysis/characters/customize/screenplay/storyboard/production → `done`/`review`/`pending`/`active`/`failed`), counts, latest render, active jobs |
| PATCH | `/api/movies/{id}` | `{title?, description?, settings?}`. `settings`: `visual_style` (`cinematic_live_action`, `anime`, `3d_animation`, `illustrated_storybook`, `fantasy_cinema`, `realistic_drama`), `adaptation_mode` (`faithful`/`condensed`/`cinematic`), `language`, `aspect_ratio` (`16:9`, `9:16`, `1:1`, `2.39:1`, `4:3`), `narration`, `dialogue`, `subtitles` (`burned`/`soft`/`off`), `preferred_ending`, `target_runtime_sec` (60–600) |
| DELETE | `/api/movies/{id}` | |
| POST | `/api/movies/{id}/screenplay/generate` | 202. Requires an approved analysis, approved main characters and saved customization |
| GET | `/api/movies/{id}/screenplay` | `{screenplay: {id, version, status, provider, is_simulated, logline, adaptation_notes, runtime_sec, scenes[]}, job}` |
| PATCH | `/api/scenes/{id}` | Edit a scene: title, location, time_of_day, characters, description, camera_direction, visual_description, `dialogue[{character, line, direction}]`, narration, audio_instructions, duration_sec. Re-runs the continuity rules; an approved screenplay returns to review |
| POST | `/api/movies/{id}/screenplay/approve` | |
| POST | `/api/movies/{id}/storyboard/generate` | 202. Requires an approved screenplay |
| GET | `/api/movies/{id}/storyboard` | `{screenplay_status, scenes[] (with storyboard: shots, lighting, composition, image), jobs[]}` |
| PATCH | `/api/storyboards/{id}` | `{shots?[], lighting?, composition?}`; resets approval |
| POST | `/api/scenes/{id}/storyboard/regenerate` | 202. Limited to `MAX_REGENERATIONS_PER_SCENE` |
| POST | `/api/scenes/{id}/storyboard/approve` | |
| POST | `/api/movies/{id}/storyboard/approve-all` | |

## Production

| Method | Path | Description |
|---|---|---|
| GET | `/api/movies/{id}/production/estimate` | `{estimate: {total_cents, runtime_sec, music_cents, assembly_cents, simulated_stages[], scenes[]}, confirm_token, balance_cents, blockers[], can_afford, providers}` |
| POST | `/api/movies/{id}/production` | `{confirm_token, accept_cost: true}`. The token is bound to the exact storyboard versions; if anything changed, the API returns 409 and asks you to re-review. Holds the credits (402 if insufficient) and queues `produce_movie`. Nothing expensive runs without this call |
| GET | `/api/movies/{id}/production` | `{movie, run, overall_progress, root, jobs[] (scene_number, scene_title), cost {estimated_cents, actual_cents, simulated_calls}, render, providers}` |
| POST | `/api/movies/{id}/production/cancel` | Cancels queued work and refunds unused credits |
| POST | `/api/movies/{id}/production/retry` | Re-queues failed or cancelled steps. Finished assets are reused, not regenerated or billed again |
| GET | `/api/movies/{id}/theatre` | 409 unless `status=completed` and a verified render exists. Returns signed `video_url`, `download_url`, `subtitles_url` (VTT), `poster_url`, the provider breakdown and cost |
| GET | `/api/jobs/{id}` | Any job the caller owns |

## Admin (role `admin`)

| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/overview` | Counts, active and failed jobs, storage bytes, estimated provider spend, usage by provider and operation, job success rates, provider status |
| GET | `/api/admin/jobs?status=&movie_id=&limit=` | Recent jobs with owner email and payload |
| GET | `/api/admin/users` | Users with books, movies, spend and balance |
| POST | `/api/admin/users/{id}/credits` | `{amount, reason}` grant |
| POST | `/api/admin/users/{id}/disable` | `{disabled}` |
| GET | `/api/admin/copyright-reports` | |
| PATCH | `/api/admin/copyright-reports/{id}` | `{status, resolution_notes?, disable_book_id?}`. With a book ID, disables the book, cancels its jobs and withdraws every render made from it |

## Rate limits

- Every authenticated user: 180 requests per minute.
- Uploads: `UPLOAD_RATE_LIMIT_PER_HOUR`.
- Screenplay generation: 20 per hour. Storyboard generation: 20 per hour. Production starts: 10 per hour.
- Signup: 10 per hour per IP. Login: 20 per 5 minutes per IP. Copyright reports: 5 per hour per IP.

The limiter is in-process. Put a shared limiter (for example at the edge or in Redis) in front of multi-instance deployments.

## Added in Phase 2

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/api/movies/{id}/usage` | owner | Usage breakdown: scenes produced, API calls by provider and step (cost, demo and failed calls), real vs demo asset counts, estimated and actual cost, credits held, refunded and consumed, failed jobs with errors |
| GET | `/api/voices` | user | Voices for characters and the narrator: `{simulated, provider, default_narrator, voices: [{id, name, description}]}` (ElevenLabs library, or the demo voices) |
| POST | `/api/admin/providers/check` | admin | One authenticated, non-generating request per configured provider: `{status, checks: {anthropic, replicate, elevenlabs: {ok, detail}}}` |

Other changes:
- `MovieSettings.narrator_voice` (optional provider voice id).
- Assets now include `references` (`character_references`, `references_used`, `references_prompt_only`) on storyboard frames.

## Added in Phase 3

- **`production_kind`** on `GET /api/movies`, `GET /api/movies/{id}`, `GET /api/movies/{id}/production` (inside `movie`) and `GET /api/movies/{id}/theatre` (inside `movie`):
  `{"kind": "ai_completed" | "mixed_completed" | "demo_completed" | "partially_completed" | "failed" | "in_progress" | "draft", "label", "scenes_produced", "scenes_total", ...facts}`. Derived from recorded assets, usage and render (see PROVIDERS.md → Production kinds).
- **`GET /api/admin/overview`** changes:
  - `usage[]` rows now have `real_calls`, `demo_calls`, `failed_calls` and `cost_source` (`reported` | `estimated` | `none`); `cost_cents` counts real calls only.
  - `real_call_success[]`: `{provider, succeeded, failed, success_rate}` for real providers only (`success_rate` is `null` without calls).
  - `movies_by_kind`: counts of finished movies by production kind.
  - `estimated_cost_cents` now sums real calls only.
- **`GET /api/system/status`** → `providers.production_mode` (`auto` | `ai` | `demo`).
- Storyboard frame assets carry `metadata.references_unapproved`; posters and thumbnails carry `metadata.source` (`AI key art` or `frame from the rendered movie`); a `poster_art` asset is recorded when a real image model painted the poster.
- ElevenLabs voice assets carry `metadata.words` (`[[word, start, end]]`), used for subtitle timing.
