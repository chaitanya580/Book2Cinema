# Phase 2 technical audit

Audit date: 2026-12-13. Audited commit: `a76c5a4` (end of Phase 1).

## Method

Each feature was checked three ways:

- **Code:** I read the handler, adapter or endpoint behind it, not just its UI.
- **Test run:** where something could run without paid credentials, I ran it.
- **New story:** I ran a public-domain story the code had never seen, built as a PDF. This was *Robert of Sicily* from Sara Cone Bryant's *Stories to Tell to Children* (1918), via the NLTK Gutenberg corpus.

**Environment limits.** No provider credentials (Anthropic, Replicate, ElevenLabs, Supabase) exist in this environment, and none were used. So every paid adapter was checked only against mocked HTTP transports and the providers' published API contracts. **No paid adapter has made a real network call.** That is stated wherever it matters.

Classification key:

| Mark | Meaning |
|---|---|
| ✅ **Fully functional** | Works end to end with no credentials, verified by running it. |
| 🟡 **Partially functional** | Real code path exists and runs, but with known gaps, or it is only verified with mocks. |
| 🎭 **Demo / simulated** | Produces placeholder output that is clearly labelled as not AI-generated. |
| ❌ **Not implemented** | No code path exists. |

## 1. Summary of findings

| Area | Class | Notes |
|---|---|---|
| Sign-up, login, logout, password reset (local auth) | ✅ | Browser e2e plus API tests. |
| Supabase Auth mode | 🟡 | Code path exists (JWT verification by JWKS or secret). Never run against a real Supabase project. |
| Data persistence across logout/login | ✅ | Everything lives in the database and storage, not in browser state. The API test re-authenticates and sees the same projects. Phase 1 browser e2e signed out but did **not** sign back in; Phase 2 adds that. |
| Cross-user isolation | ✅ | Every query is scoped by `owned()`. Verified in the API tests and browser e2e ("Movie not found."). |
| File upload, validation and rights declaration | ✅ | PDF, EPUB, DOCX, TXT. Size, type, zip-bomb, rate-limit and rights checks are all tested. |
| PDF text extraction | ✅ / 🟡 | Text extraction works (1,845 of 1,838 source words recovered; the extra words are the byline). **Title is not detected from the PDF's first heading**: the book became "Part 1", and the byline leaked into the logline. |
| Chapter detection | 🟡 | Works on books with "Chapter N" markers. A single story falls back to "Part 1". Usable, but the title is lost. |
| Story analysis with Claude | 🟡 | Full prompt chain with structured outputs (analyze chapter → synthesize → characters/locations/timeline). Only verified with a mocked SDK; no real API call has been made. |
| Story analysis without Claude (heuristic) | 🟡 (weak) | It does read the uploaded text, with no hardcoded data, but quality is poor on a new story. See §3. |
| Curated sample analysis | 🎭 | Used **only** for the bundled demo book (`is_demo`), and labelled "Curated sample". Never used for uploads; verified in code (`payload.curated` is set only by `/demo/project`). |
| Character bible editing and approval | ✅ | The edit, add, delete and approve endpoints and UI all work. |
| Character portraits (Replicate) | 🟡 | Adapter exists (flux-kontext-pro), tested with a mocked transport only. Portraits are saved to storage (Supabase Storage in production) and become the character's primary reference. |
| Character portraits without a key | 🎭 | A Pillow-drawn card stamped "DEMO", marked `is_simulated`. |
| Character consistency in storyboards | 🟡 | Reference images are collected per scene, but **only the first character's reference is sent** to the image model. Kontext takes one `input_image`, so multi-character scenes lose consistency for every character after the first. |
| Voice selection per character | 🟡 | `voice_id` is stored and editable in the API, and auto-picked from the description. **There is no UI to choose it** and no narrator choice. |
| Screenplay from the uploaded book | 🟡 | With Claude: generated per scene from the actual chapter text plus the story bible, then reviewed against the source. Without Claude: scenes are built from the book's real paragraphs and quoted dialogue, which is faithful but stilted. The curated screenplay is only used for the demo book. |
| Screenplay editing, approval and continuity check | ✅ | Per-scene edit, approve, and a rules-based continuity check (plus a model review when Claude is configured). |
| Storyboard images | 🟡 / 🎭 | Real adapter exists (Replicate, prompt from Claude's shot list). Without a key the frames are labelled demo cards. Per-scene regeneration and approval work. |
| Video generation (Replicate Kling) | 🟡 | Adapter exists: start frame is the approved storyboard image, shots are grouped into segments of 10 s or less, and it polls with a timeout. Tested with mocks only. **The model id is fixed in config; there is no adapter registry for other providers.** |
| Video without a key | 🎭 | FFmpeg Ken-Burns over the storyboard frame, with a burned-in "DEMO PLACEHOLDER – NOT AI-GENERATED" watermark. |
| Voices, music, SFX (ElevenLabs) | 🟡 | Adapters exist for TTS, `/v1/music` and `/v1/sound-generation`, tested with mocks only. |
| Voices, music, SFX without a key | 🎭 | espeak-ng speech, FFmpeg-synthesised tones and noise, all labelled simulated. |
| Background jobs | ✅ | Durable database queue: leases, heartbeat, reaper, retries with backoff, idempotency keys. It is not in-memory. Postgres SKIP LOCKED test passes on Postgres. |
| Scene completion check | 🟡 | Each asset is uploaded before it is recorded, and `find_asset` checks storage existence. But `h_produce_scene` marks a scene `produced` without re-checking that every expected asset exists, has a non-zero size and decodes. The final assembly does re-check everything. |
| Failure handling and retries | ✅ | Transient vs permanent errors, a job-level retry, a production retry that reuses finished assets, and refunds on failure. All tested. |
| FFmpeg assembly | ✅ | Per-scene mixing (voice ducking over music and SFX), subtitles (burned or as a VTT/SRT sidecar), titles and credits, then the final MP4. Verified with ffprobe **and** a full decode before "completed". A demo run produced a 200.6 s 1280×720 file. |
| Cost estimate and explicit confirmation | ✅ | An itemised estimate, a confirm token bound to the storyboard versions, a credit hold before any paid job, and refunds of unused credits. |
| Usage and cost display | 🟡 | Estimate plus actual cost and the number of simulated calls on the production page; totals in the admin panel. **Missing:** a per-project usage breakdown (scenes generated, API calls by provider, credits consumed, failed generations). |
| Demo vs real labelling | 🟡 | The site-wide banner, per-stage provider status, a DEMO stamp on frames and video, and `includes_simulated` on renders. **Gaps:** individual assets in the storyboard and theatre do not show a real/demo badge, and failed and pending generations are only visible as job states. |
| Provider connection check | ❌ | No way to test that a configured key actually works before spending. |
| Licensed music library | ❌ | Music is generated (ElevenLabs Music) or simulated; no stock-library adapter. |
| Public sharing | ❌ (deliberately) | Movies are private and media URLs are signed. Sharing is not built, by design. |
| Deployment (Render, Netlify, Supabase) | 🟡 | Dockerfile, `render.yaml`, `netlify.toml` and docs exist. **Not deployed**, at the owner's request. The Docker build was not run (no Docker daemon here); a clean venv install and import of `app.main` and `app.worker` succeeded. |

## 2. Answers to the specific questions

- **Which features are genuinely functional?** Everything that needs no paid provider:
  - auth and isolation;
  - uploads and extraction;
  - the job queue;
  - editing, approval and confirmation gates;
  - credits and refunds;
  - FFmpeg assembly and verification;
  - the theatre player and downloads.
- **Which use demo data?** Only the bundled demo story (*The Elves and the Shoemaker*). Its analysis and screenplay are curated JSON, labelled "Curated sample".
- **Which use simulated responses?** Every media stage without a key: portraits, storyboards, video, voices, music, SFX. Each asset is stored with `is_simulated=true`.
- **Which are hardcoded?**
  - The curated demo JSON.
  - The heuristic analyser's fixed phrases ("Not described in the text", "appear together in the story", "Fiction (genre not determined…)").
  - A short noun list in the heuristic analyser biased toward the demo story (shoemaker, elves, workshop).
  - Five ElevenLabs default voice ids.
- **Which AI providers are integrated?**
  - Anthropic Claude: analysis, screenplay, storyboard shot lists, continuity review.
  - Replicate: `black-forest-labs/flux-kontext-pro` images and `kwaivgi/kling-v2.1` video.
  - ElevenLabs: TTS, Music, Sound Effects.

  All are integrated in code. **None has been exercised with a real key** in this environment.
- **Does PDF extraction work?** Yes for text (pypdf with cleanup of paragraphs, hyphenation and headers/footers). Title detection for PDFs without metadata is weak.
- **Does character generation actually work?**
  - Character *extraction* works with Claude (mocked) and poorly without it.
  - Portrait *generation* is real code against Replicate but unverified without a key; otherwise it is a labelled demo card.
- **Does the screenplay use the uploaded story?** Yes. Both code paths read the uploaded chapters; only the demo book uses curated text. The heuristic screenplay is faithful but mechanical.
- **Does the storyboard produce real images?** Only with `REPLICATE_API_TOKEN`; otherwise labelled demo frames.
- **Is video generation connected?** Connected to Replicate Kling through an adapter. It needs a key, and other video providers cannot be selected yet.
- **Does FFmpeg work?** Yes, verified end to end with real decoding.
- **Does data persist after logout and login?** Yes. Data lives in the database and storage, not in browser state. Verified at the API level; browser-level re-login is added to the Phase 2 e2e.

## 3. New-story probe (no AI configured)

Input: *Robert of Sicily* as a one-story PDF (1,838 words). Heuristic analyser output, verbatim where shown:

| Field | Output | Verdict |
|---|---|---|
| Title | `Part 1` | Wrong. The heading "Robert of Sicily" was not used. |
| Logline | starts "Robert of Sicily By Sara Cone Bryant (public domain, 1918) An old legend says…" | The byline leaked in. |
| Characters | The King, **Sicily**, Robert, **Pope**, King, **Robert's**, **Rome**, **Latin**, The Man, Emperor | Places, a language and a possessive counted as characters. "Robert", "The King" and "King" are one person. The Angel, the second lead, is missing. |
| Appearance | "Not described in the text" for everyone | Ignores descriptions in the text ("dressed in his royal robes", "in the jester's motley"). |
| Relationships | "appear together in the story" | No kinship or role (the text says "brother to the Great Pope"). |
| Genre / themes | "Fiction (genre not determined…)" / none | No signal. |
| Ending | "…they found their king kneeling by his throne, absorbed in silent prayer." | Correct last line, but too short to preserve the resolution. |

Conclusion: without Claude the app is honest (it does not invent content and labels itself non-AI), but the analysis is not useful for a new book. Phase 2 improves the heuristic path and keeps it clearly labelled. The intended path for a real product is Claude.

## 4. Phase 2 work plan arising from this audit

1. **Analysis without AI:**
   - title from the first heading, and the byline stripped from the text;
   - character detection that rejects places, languages and possessives and merges aliases (Robert / the King);
   - appearance and clothing pulled from descriptive sentences;
   - kinship and role relationships;
   - a scored extractive summary;
   - a multi-sentence ending;
   - genre and theme cues;
   - no demo-specific vocabulary.
2. **Multi-character consistency:** use a multi-reference image model when a scene has more than one approved character, falling back to a labelled single-reference image.
3. **Video provider registry:** select the provider and model via `VIDEO_PROVIDER` and `REPLICATE_VIDEO_MODEL`, with per-model input mapping instead of one hardcoded input shape.
4. **Provider connection check:** a cheap authenticated request per provider (no generation), from the admin panel and a CLI script.
5. **Voices:** a character voice picker and a narrator voice setting; voice lists fetched from ElevenLabs when configured.
6. **Scene verification:** a scene is only `produced` after every expected asset exists in storage, is non-empty, and (for media) is probed.
7. **Usage panel:** per-project usage by provider and operation, number of generated scenes, failed generations, credits held, spent and refunded.
8. **Asset labelling:** real / demo / failed / pending badges on storyboards, production scenes and the theatre.
9. **Tests and e2e:** a new-story e2e and re-login persistence, plus docs (`PROVIDERS.md`, deployment updates).

The status of each item after Phase 2 is recorded in §5.

## 5. Status after Phase 2

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Analysis without AI | ✅ Done | *Robert of Sicily*: title and author come from the page and the byline is removed from the text. The cast is Robert (merged with "the king" and "the jester"), the Courtiers, the Pope, the Emperor, the Sexton, the Angel and the Monks; no places or languages. Clothing comes from the text ("dressed in the king's royal robes; he wore the royal crown"). Relationship from the text: "Robert is brother to The Pope". Genre "Legend / Religious tale (estimated…)", themes include pride and humility. The ending is kept verbatim (last five sentences). `tests/test_story_analysis.py` |
| 1b | Non-AI screenplay | ✅ Done | Each scene adapts only its own passage, so nothing repeats. Spoken words are budgeted to the scene length: the unseen story rendered at 4:02 against 4:00 requested (it was 11:41 before the fix). Every dialogue line is verbatim from the book. |
| 2 | Multi-character consistency | ✅ Code, 🟡 unverified live | Two references go to `multi-image-kontext-pro`; further characters are described in the prompt and recorded on the asset. Storyboard UI lists the references used. Mocked-HTTP test. |
| 3 | Video provider registry | ✅ Code, 🟡 unverified live | `VIDEO_PROVIDER`, plus a per-model input mapping (kling-v2.1 built in, others configurable). Estimates use the provider's own billable lengths. |
| 4 | Provider connection check | ✅ Done | Admin button and `scripts/check_providers.py`; tested with mocks (ok, rejected, not set). |
| 5 | Voices | ✅ Done | Character voice picker, narrator voice setting, `/api/voices` (ElevenLabs `/v1/voices` or demo voices). Browser e2e chooses a voice and it survives sign-out and sign-in. ElevenLabs music now forces instrumental output; SFX allows up to 30 s. Request formats checked against the official SDK source. |
| 6 | Scene verification | ✅ Done | Each provider file is probed before it is stored or billed. A scene is `produced` only when every expected asset is present at its recorded size. Test: a provider returning a corrupt MP4 → nothing stored or billed, scene not produced, movie failed, credits refunded. |
| 7 | Usage panel | ✅ Done | `/api/movies/{id}/usage`, plus a panel on the production and theatre pages. Test with a fake paid provider: costs, retries, real vs demo counts, ledger consumption equals actual cost; other users get 404. |
| 8 | Asset labelling | ✅ Done | `AssetBadge`: "AI-generated · provider", "Demo placeholder", "Generating…" or "Generation failed", on portraits and storyboard frames. The theatre and usage panel show real vs demo counts. Unit test: a demo asset can never show the AI label. |
| 9 | Tests and e2e | ✅ Done | Backend 46 passed, 1 skipped; Vitest 19; both browser journeys pass. |

**Still requires configuration (cannot be completed without credentials):**
- `ANTHROPIC_API_KEY`: AI analysis, screenplay, storyboard and continuity review.
- `REPLICATE_API_TOKEN`: real portraits, storyboard frames and video. Confirm the model input names in PROVIDERS.md on replicate.com first.
- `ELEVENLABS_API_KEY`: real voices, score and SFX.
- Supabase (database, auth, storage) for multi-user production. Run Admin → **Test provider keys** after setting the keys.
