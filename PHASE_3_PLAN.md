# Phase 3 — Real AI integration: technical plan

Written before any Phase 3 change, from a read of the code at commit `53d4705`.

## 1. Starting point (what already exists)

| Priority | Already in the code | Ever run against the real service? |
|---|---|---|
| 1 Claude | `ClaudeIntelligence` (`app/services/intelligence.py`) does chapter analysis → whole-book synthesis → scene plan → scene scripts → storyboards → continuity review, with structured outputs, a validation retry, refusal handling and the server-side fallback. Selected automatically when `ANTHROPIC_API_KEY` is set; a Claude error fails the job, it never falls back to the heuristic. | No |
| 2 Images | `ReplicateImage`: portraits, extra reference variations, storyboard frames with one or two character references (FLUX Kontext). Storage adapter for Supabase (`SupabaseStorage`) used for every asset. | No |
| 3 Voice | `ElevenLabsVoice`, `ElevenLabsMusic`, `ElevenLabsSFX`; voice choice per character and narrator. | No |
| 4 Video | `ReplicateVideo` (Kling v2.1 image-to-video) behind the `VideoProvider` interface and the `VIDEO_PROVIDER` registry; jobs run in the durable database queue with retries and progress. | No |
| 5 Render | FFmpeg assembly, `ffprobe` verification of every file and of the final MP4. | Yes (with demo assets) |
| 6 Status | Assets carry `is_simulated`; usage panel splits real/demo calls. | n/a |

## 2. Gaps found

1. **Heuristics outside demo mode.** With some keys set and not others, the app silently mixes stages
   (e.g. real Replicate images over a heuristic screenplay). Nothing lets an operator say "AI only".
2. **Approved references.** Storyboards use each character's *primary* reference whether or not the user
   approved it.
3. **Posters/thumbnails** are a still taken from the rendered movie, even when a real image model is available.
4. **Paying twice on retry.** If a video job times out or the worker restarts while Replicate is still
   working, the retry creates a *new* prediction — billed again — instead of collecting the first one.
5. **Subtitle timing** is estimated by splitting each voice line in proportion to its length.
6. **Status.** A completed movie is just "completed"; nothing says whether it was produced by real AI,
   by demo placeholders, or by a mix. Partially produced runs look like plain failures.
7. **Admin.** Provider usage is not split into real vs demo calls; costs are not labelled as reported vs
   estimated; failed provider calls are not recorded at all, so no real-call success rate can be shown.
8. **No end-to-end real run** has ever been done, and none can be done in this session (no keys).

## 3. Design

- **`PRODUCTION_MODE` = `auto` | `ai` | `demo`.** `auto` keeps today's behaviour (each stage real if its key
  exists, otherwise its labelled demo adapter). `ai` refuses to start the API/worker unless every provider
  key is present, never constructs a demo adapter and never uses the heuristic analyser; a mis-configured
  `ai` deployment fails loudly at start-up instead of producing placeholders. `demo` forces demo adapters
  even if keys exist (useful for free UI testing).
- **Approved references only.** Storyboards and posters use a character's reference only when the
  reference is approved; characters without one are described in the prompt and the frame's metadata lists
  them under `references_unapproved`.
- **AI poster and thumbnail.** When the image provider is real, assembly asks it for a poster (title-free
  key art conditioned on the approved references of the main characters), then adds the title with FFmpeg
  and derives the thumbnail. With a demo image provider the existing frame-grab poster stays.
- **Prediction resume.** The Replicate client stores the prediction id on the running job (in its own
  committed transaction) as soon as the prediction is created, keyed by a hash of model + inputs. A retry
  of the same job first looks up that id and resumes polling it.
- **Synced subtitles.** ElevenLabs voice uses `POST /v1/text-to-speech/{voice_id}/with-timestamps`
  (checked against the official `elevenlabs-python` SDK: response `audio_base64` + `alignment` with
  `characters`, `character_start_times_seconds`, `character_end_times_seconds`). Word timings are stored on
  the voice asset and subtitle cues are cut at real word boundaries. Demo voices keep proportional timing.
- **Production kind** (derived, no schema change): `ai_completed`, `demo_completed`, `mixed_completed`,
  `partially_completed` (run stopped after some scenes were produced), `failed`, or `in_progress`/`draft`.
  An `ai_completed` movie needs: a verified render, an AI (non-simulated) analysis and screenplay, and no
  simulated asset or usage record in the run. Shown on the dashboard, project, theatre and admin pages.
- **Admin.** Usage grouped by provider/operation with real and demo calls counted separately; each cost
  labelled `reported` (Claude: tokens returned by the API × list price) or `estimated` (Replicate,
  ElevenLabs: list price × units, since neither API returns a price per request). Failed provider calls are
  recorded (`success = false`, cost 0) so the real-call success rate is computed from actual calls; when
  there are no real calls the page says so instead of showing a rate.
- **Real-run script.** `scripts/real_run.py` drives Upload → Analyse → Characters → Screenplay → Storyboard
  → Produce → Render → verify through the public API with a hard spend cap and a short runtime, refuses to
  start unless all providers are real, and prints the production kind and costs at the end.

## 4. Credentials

| Variable | Used for | Notes |
|---|---|---|
| `ANTHROPIC_API_KEY` | analysis, screenplay, storyboard, review | server-side only |
| `REPLICATE_API_TOKEN` | portraits, references, storyboard frames, poster, video | model input names checked on first real run (`GET /v1/models/{owner}/{name}` is free) |
| `ELEVENLABS_API_KEY` | narration, dialogue, SFX, music | music needs a plan that includes it |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `STORAGE_BACKEND=supabase` | Postgres + private storage bucket | |
| `PRODUCTION_MODE=ai` | refuse demo fallbacks | optional; `auto` by default |

## 5. Test plan

- Unit/integration tests with mocked HTTP for each new behaviour (mode guard, approved references,
  poster, prediction resume, timestamps → cues, production kind, admin split, failed-call recording).
- Full backend suite and the two browser journeys in demo mode (regression).
- The real end-to-end run (`scripts/real_run.py`) **cannot be run in this session** because no provider
  keys are available here; it is ready for the first run with keys, and the README will not claim full AI
  functionality until that run has passed.

## 6. Status after implementation

| Plan item | Done | Evidence |
|---|---|---|
| `PRODUCTION_MODE` (`auto` / `ai` / `demo`); no heuristic in AI mode | Yes | `test_ai_mode_refuses_missing_keys_and_never_uses_demo`, `test_demo_mode_ignores_keys`; API and worker refuse to start in `ai` mode without all keys |
| Approved references only | Yes | paid-flow test: frames list `character_references`; un-approving a look removes it (`references_unapproved`) |
| AI poster and thumbnail | Yes | paid-flow test: one `poster_image` call, title-free prompt, 800×1200 poster and 640×360 thumbnail marked `AI key art` |
| Replicate prediction resume | Yes | resume test: retry does a GET of the saved prediction and no POST; ids persist on the job row |
| Word-timed subtitles | Yes | alignment → words → cues test; FFmpeg render test with word timings |
| Every generated image verified before storage | Yes | portraits, storyboard frames and poster art now decode-checked like audio and video |
| Production kind | Yes | API, dashboard, project header, theatre, admin; flip test covers all five kinds |
| Admin real/demo/failed split, cost source, real-call success | Yes | paid-flow test; screenshot: "No real provider calls yet" instead of a made-up rate |
| Failed provider calls recorded | Yes | corrupt-output and retry tests: failures recorded at cost 0 against the provider that failed |
| Real-run script | Yes | refuses without keys; `--allow-demo` run completed Upload → Watch and reported "Demo completed" (exit 5) |
| **Real end-to-end run with real providers** | **No** | No provider keys in this environment. This is the remaining step. |
