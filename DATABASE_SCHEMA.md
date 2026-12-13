# Database schema

Source of truth: `supabase/migrations/`, applied in order.

| File | Contents |
|---|---|
| `20261213000001_core_schema.sql` | Tables, foreign keys, check constraints, indexes, `updated_at` triggers, and the `handle_new_user` trigger that creates a profile for every `auth.users` row |
| `20261213000002_rls_and_storage.sql` | `is_admin()`, row-level security on every user table, the private `book2cinema` bucket and its storage policies |

`backend/app/db/models.py` mirrors these tables in SQLAlchemy. The ORM creates them only on SQLite for local development; on Postgres the migrations are authoritative. The extra `local_auth_credentials` table exists only when `AUTH_MODE=local`.

## Entity overview

```
auth.users ─1:1─ profiles ─┬─< books ─┬─< book_chapters
                           │          ├─< story_analyses (versioned)
                           │          ├─< characters ─< character_references >─ generated_assets
                           │          └─< movies ─┬─< screenplays (versioned) ─< scenes ─< storyboards (versioned)
                           │                      ├─< generation_jobs (self-referencing parent_job_id)
                           │                      ├─< generated_assets
                           │                      └─< movie_renders
                           ├─< usage_records
                           └─< credit_transactions
copyright_reports (public insert, admin read)
```

Every user-owned table carries `user_id` (denormalised on purpose). RLS policies and the API ownership check (`owned()` in `backend/app/api/deps.py`, which returns 404 to non-owners) can then work without joins.

## Tables

| Table | Purpose | Key columns |
|---|---|---|
| `profiles` | One row per user | `role` (`user`/`admin`), `credits_balance` (≥ 0, 1 credit = 1 US cent), `is_disabled` |
| `books` | Uploaded source files | `file_format`, `sha256`, `storage_path`, `status` (`uploaded`→`extracting`→`extracted`→`analyzing`→`analyzed`, or `failed`/`disabled`), `word_count`, `rights_declaration` jsonb (basis, statement, accepted_at, hashed IP), `is_demo` |
| `book_chapters` | Extracted text, one row per chapter | `chapter_index` (unique per book), `content`, `summary` |
| `story_analyses` | Versioned global analysis | `version`, `status` (`pending`/`completed`/`approved`/`failed`), `provider`, `is_simulated`, `data` jsonb (`StoryAnalysisData`) |
| `characters` | Character bible | descriptive fields, `voice_id`, `importance`, `approved` |
| `character_references` | Reference portraits | `asset_id`, `is_primary`, `approved` |
| `movies` | One adaptation project | `status` (`draft`/`screenplay`/`storyboard`/`ready`/`producing`/`rendering`/`completed`/`failed`/`cancelled`), `settings` jsonb (style, mode, language, aspect ratio, narration, dialogue, subtitles, ending, runtime, production run), `estimated_cost_cents`, `actual_cost_cents`, `demo_mode`, `visibility` (always `private`) |
| `screenplays` | Versioned screenplay | `status` (`generated`/`approved`/`superseded`), `provider`, `is_simulated`, `data` (logline, adaptation notes) |
| `scenes` | Scenes of a screenplay | location, time, characters, description, camera, dialogue jsonb, narration, audio notes, `duration_sec`, `source_chapters`, `continuity` jsonb, `regeneration_count` |
| `storyboards` | Versioned shot plan per scene | `shots` jsonb, `lighting`, `composition`, `image_asset_id`, `status` |
| `generation_jobs` | Durable job queue | `job_type`, `stage`, `status` (`PENDING`/`PROCESSING`/`COMPLETED`/`FAILED`/`CANCELLED`), `progress`, `payload`, `result`, `retry_count`/`max_retries`, `idempotency_key` (unique), `run_after`, `locked_by`/`locked_at` (heartbeat), `parent_job_id` |
| `generated_assets` | Every stored media file | `asset_type`, `storage_path`, `provider`, `model`, `is_simulated`, `prompt`, `idempotency_key` (unique, so a retry reuses the asset instead of paying again) |
| `movie_renders` | Final outputs | `status` (`pending`/`rendering`/`verified`/`failed`), video/subtitle/poster/thumbnail paths, `probe` jsonb, `sha256`, `includes_simulated`, `verified_at` |
| `usage_records` | Provider calls and costs | `provider`, `operation`, `units`, `unit_type`, `cost_cents`, `latency_ms`, `success`, `is_simulated`, `idempotency_key` |
| `credit_transactions` | Credits ledger | `amount` (negative = hold, positive = grant/refund), `kind`, `idempotency_key` (unique, e.g. `hold:{movie}:r{run}:initial`, `refund:{movie}:r{run}:{n}`, `signup:{user}`) |
| `copyright_reports` | Takedown requests | `status` (`open`/`reviewing`/`actioned`/`rejected`), `resolution_notes` |

## Indexes

- Every foreign key used in lookups is indexed (`*_user_id`, `*_book_id`, `*_movie_id`, `*_scene_id`).
- The queue index on `generation_jobs (status, run_after)` lets workers claim with `FOR UPDATE SKIP LOCKED`.
- `generation_jobs (movie_id, status)` serves production progress queries.
- Unique `idempotency_key` columns enforce exactly-once side effects.

## Security

- **RLS** is enabled on every table. Users may `select` their own rows (`user_id = auth.uid()`). Admins (`is_admin()`) may select everything.
- **Profiles:** a user may update only `display_name` (column-level grant), so they cannot change their role or credits.
- **Writes** go through the FastAPI backend, which uses the database owner role and enforces ownership itself. RLS is the second layer for any direct Supabase client access.
- **Storage:** the bucket is private. Objects live under `<user_id>/…`, and the storage policy allows reads only when the first path segment equals `auth.uid()`. The backend serves media through short-lived signed URLs.
- **Copyright reports:** anyone may insert; only admins may read.

## Local Postgres without Supabase

`supabase/local/00_supabase_shim.sql` emulates `auth.users`, `auth.uid()`, the `storage` schema and the `anon`/`authenticated` roles, so the real migrations can be applied to plain PostgreSQL 16 for tests. See TESTING.md.
