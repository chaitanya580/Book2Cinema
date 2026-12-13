# Provider integrations

Each AI stage runs through an adapter with one interface (`backend/app/providers/`). The registry
(`registry.py`) chooses the **real adapter when its key is set** and the **demo adapter** otherwise.

Demo adapters are marked `is_simulated`. Their output is stored with that flag, watermarked, labelled "Demo placeholder" in the UI, and costs 0 credits. A movie containing any demo asset is labelled as a demo render.

Keys exist only on the backend (API and worker environment). The frontend never sees them.

## Check that keys work (no cost)

- **Admin dashboard:** Admin → Overview → Providers → **Test provider keys**.
- **CLI:** `cd backend && python scripts/check_providers.py`

Both make one authenticated, non-generating request per provider:

| Provider | Request |
|---|---|
| Anthropic | `models.retrieve(ANTHROPIC_MODEL)` |
| Replicate | `GET /v1/account` |
| ElevenLabs | `GET /v1/user` (also reports the remaining characters) |

Each provider reports `ok`, `failed` (with the reason) or `not set`.

## Stage by stage

| Stage | Real adapter | Key | Demo adapter |
|---|---|---|---|
| Story analysis, screenplay, storyboard shot lists, continuity review | Claude via the Anthropic SDK (`llm.py`, `services/intelligence.py`) | `ANTHROPIC_API_KEY` | Non-AI text analysis (`services/storytext.py`) |
| Character portraits, storyboard frames | Replicate `black-forest-labs/flux-kontext-pro`; `flux-kontext-apps/multi-image-kontext-pro` when 2+ characters are in a scene | `REPLICATE_API_TOKEN` | Pillow cards stamped "DEMO PLACEHOLDER – NOT AI-GENERATED" |
| Video clips | Replicate image-to-video, default `kwaivgi/kling-v2.1` | `REPLICATE_API_TOKEN` | FFmpeg camera moves over the frame, with a burned-in demo watermark |
| Narration and dialogue | ElevenLabs text-to-speech | `ELEVENLABS_API_KEY` | espeak-ng |
| Score | ElevenLabs Music (`/v1/music`, `force_instrumental`) | `ELEVENLABS_API_KEY` | FFmpeg-synthesised tones |
| Sound effects | ElevenLabs Sound Effects (`/v1/sound-generation`) | `ELEVENLABS_API_KEY` | FFmpeg-synthesised ambience |

## Production mode

`PRODUCTION_MODE` decides what happens when a key is missing:

| Value | Behaviour |
|---|---|
| `auto` (default) | Each stage uses its real provider when its key is set, otherwise its clearly labelled demo adapter. |
| `ai` | All three keys are required. The API and the worker refuse to start without them, no demo adapter is ever built, and the non-AI text analyser is never used. Use this for a real deployment. |
| `demo` | Demo adapters everywhere, even if keys are set. Free UI testing. |

### Claude (story)

- **Request:** model `ANTHROPIC_MODEL` (default `claude-opus-5-5`), with adaptive thinking, `effort` set by `ANTHROPIC_EFFORT`, and structured outputs (`output_config.format` with a JSON schema generated from the Pydantic models). Responses are streamed.
- **Refusals:** server-side refusal fallback is enabled (`server-side-fallback-2026-07-01`, `fallbacks="default"`), and a `refusal` stop reason becomes a permanent error.
- **Validation:** responses are validated with Pydantic. On a validation failure the model gets one repair turn, which sends its own response back unchanged together with the validation errors.
- **Prompts:** every prompt includes the book's actual text for that chapter or scene. A continuity review compares each scene with its source passage.
- **Not verified:** no real API call has been made from this environment, only mocked-SDK tests.

### Replicate (images and video)

- **Prediction flow:** `POST /v1/models/{owner}/{name}/predictions` with the `Prefer: wait=60` header. The worker then polls `urls.get` until the prediction finishes or `VIDEO_POLL_TIMEOUT_SECONDS` passes, and downloads the output.
- **No paying twice on retry:** the moment a prediction is created, its id is saved on the job row (`result.replicate_predictions`, keyed by a hash of model + inputs) in its own transaction. If the job is retried (timeout, worker restart), it first looks that prediction up and keeps waiting for it; it only creates a new one if the old one failed or no longer exists.
- **Error handling:** 429 and 5xx responses and timeouts are retryable. Other 4xx responses and safety rejections are permanent.
- **Character consistency:**
  - A character's primary portrait is the reference for every scene they appear in, **only once the user has approved that look**. Characters without an approved look are described in the prompt only, and the frame records them under `references_unapproved`.
  - With one character in a scene, the frame model gets `input_image`.
  - With two or more, the multi-image model gets `input_image_1` and `input_image_2`, and the prompt names who is in each reference.
  - Kontext models accept at most two references. Any further characters are described only in the prompt, and the storyboard asset records that ("described only: …" in the UI).
  - The video model is conditioned on the approved storyboard frame (`start_image`), so the characters carry through to the clip.
- **Posters and thumbnails:** with a real image provider, assembly generates title-free 2:3 key art from the logline, setting and tone, conditioned on the approved references of up to two main characters. The title is added by Book2Cinema (never by the model), and the 16:9 thumbnail is cut from the same art. Both are recorded with `source: "AI key art"`. With the demo image provider, the poster is a frame from the rendered movie.
- **Switching video models:** set `VIDEO_PROVIDER` (`auto`, `replicate` or `demo`) and `REPLICATE_VIDEO_MODEL`.
  - Models listed in `VIDEO_MODEL_INPUTS` (`media.py`) use their own input mapping. `kwaivgi/kling-v2.1` is mapped to `start_image`, `duration` 5 or 10, `mode` and `negative_prompt`.
  - For any other model, set `REPLICATE_VIDEO_IMAGE_FIELD` and `REPLICATE_VIDEO_DURATIONS` to match that model's schema on replicate.com.
  - **To add a non-Replicate video provider:** implement `VideoProvider.generate()` (and `billed_seconds()` if it bills in fixed lengths), then add a branch in `registry._video()`.
- **Verification status:** the input names above follow Replicate's published model schemas as of writing. They **could not be re-checked from this build environment** because replicate.com is not reachable here. Check them on each model's API page before production use, and run the provider check.

### ElevenLabs (voices, music, SFX)

These request formats were checked against the official `elevenlabs-python` SDK source:

| Capability | Request |
|---|---|
| Speech | `POST /v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128` with `text`, `model_id` (`ELEVENLABS_MODEL`) and `voice_settings`. The JSON response carries `audio_base64` and `alignment` (`characters`, `character_start_times_seconds`, `character_end_times_seconds`); the per-word timings are stored on the voice asset and subtitle cues are cut where the words are actually spoken. Lines over 5,000 characters are rejected before any call. |
| Music | `POST /v1/music` with `prompt`, `music_length_ms` (clamped to 3,000–600,000), `model_id` (`ELEVENLABS_MUSIC_MODEL`) and `force_instrumental: true`, so the score never has vocals over dialogue. |
| Sound effects | `POST /v1/sound-generation` with `text`, `duration_seconds` (clamped to the API's 0.5–30 s) and `prompt_influence`. |
| Voice list | `GET /v1/voices`, served to the UI by `GET /api/voices` and cached for 10 minutes. |

**Voice choices.** Choose a voice per character in the character studio, and a narrator voice under Customize → Narrator voice. When none is chosen, a voice is picked from the character's description (gender and age cues). Voice IDs from the other mode (demo vs ElevenLabs) are replaced automatically.

**Licensing.** Music is generated, not taken from a stock library, so no third-party music licence is involved. Check ElevenLabs' current terms for commercial use of generated audio on your plan.

## What happens to every generated file

1. **Verify.** The provider returns a file. The worker checks that it exists, is not empty, and decodes as the expected media (an `ffprobe` stream check). A file that fails is retried and is never stored or billed.
2. **Store and record.** The file is uploaded to storage (local disk, or Supabase Storage in production), and its asset and usage are recorded under one idempotency key, so a retry never bills twice.
3. **Mark the scene produced.** A scene becomes `produced` only after every expected clip, voice line and SFX file is present in storage at its recorded size.
4. **Mark the movie completed.** A movie becomes `completed` only after the final MP4 passes `ffprobe` and a full decode, and its stored size matches the rendered file.

## Costs

- **Before production:** the estimate (`services/costs.py`, `PRICING`) uses provider list prices. Production starts only after the user accepts an itemised estimate whose confirmation token is bound to the exact approved storyboard versions. Credits are held, and the unused part is refunded when production ends, fails or is cancelled.
- **Per project:** `GET /api/movies/{id}/usage` and the Usage panel on the production and theatre pages show:
  - scenes produced;
  - API calls by provider and step;
  - real vs demo asset counts;
  - estimated and actual cost;
  - credits held, refunded and consumed;
  - failed generations with their errors.
- **Update `PRICING`** to your contracts. Actual provider invoices can differ.
- **Reported vs estimated.** Claude returns the tokens it billed, so its cost is *reported* usage × list price. Replicate and ElevenLabs return no price per request, so their costs are *estimated* (units × list price). The admin usage table labels each row accordingly.
- **Failed calls** are recorded too (cost 0, `success = false`), so the admin page's real-call success rate is computed from real calls only. While no real call has been made it says so instead of showing a rate.

## Production kinds

Every movie is classified from recorded facts (`app/services/production_status.py`), never from settings:

| Kind | Meaning |
|---|---|
| `ai_completed` — AI production completed | Verified render; AI analysis and screenplay; no demo asset or demo call anywhere in the movie |
| `mixed_completed` — Completed · partly AI | Verified render with both real AI output and demo placeholders |
| `demo_completed` — Demo completed | Verified render made only from demo placeholders |
| `partially_completed` | Production failed after some scenes were produced |
| `failed` | Production failed before any scene was produced |

The kind is shown on the dashboard, project header and theatre, and counted on the admin page.

## First real run

`backend/scripts/real_run.py` drives Upload → Analyse → Characters → Screenplay → Storyboard → Produce → Render → download and probe through the API. It refuses to start while any stage would use a demo provider, stops at the estimate unless `--yes` is given and the estimate is under `--max-cost-usd`, and exits 0 only when the result is `ai_completed` and the MP4 probes as H.264/AAC of the reported length. See DEPLOYMENT.md §4.
