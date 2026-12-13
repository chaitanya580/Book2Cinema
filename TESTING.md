# Testing

## Summary

| Suite | Command | What it covers |
|---|---|---|
| Backend unit and integration | `cd backend && .venv/bin/python -m pytest -q` | Extraction (PDF/EPUB/DOCX), chapter detection, analysis, the complete 17-step workflow end to end through real FFmpeg, security (auth, ownership isolation, RLS-equivalent 404s, upload validation, rights declaration, rate limits), job retries and idempotency, the credit ledger (hold/refund/no double charge), provider adapters (mocked HTTP for Anthropic, Replicate and ElevenLabs), demo-provider labelling, output verification |
| Backend on Postgres | `TEST_DATABASE_URL=postgresql://… .venv/bin/python -m pytest -q` | The same suites against real Postgres with the Supabase migrations, plus `test_postgres_queue.py` (concurrent `SKIP LOCKED` claims) |
| Frontend unit | `cd frontend && npm test` | Validation helpers (password, file type and size, safe redirects), formatting, `JobProgress`, `ProgressBar`, and the demo-mode banner naming every simulated stage |
| Frontend types and lint | `npm run typecheck && npm run lint` | |
| Browser end to end | `cd frontend && npm run test:e2e` (servers running) | Playwright runs the whole user journey in Chromium (below) |

## Backend setup

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

The tests need `ffmpeg`/`ffprobe` (with libass) and `espeak-ng` on the PATH. On Debian or Ubuntu:

```bash
sudo apt-get install -y ffmpeg espeak-ng fonts-dejavu-core
```

Tests use a temporary SQLite database and storage directory, run the job worker in-process (`conftest.run_jobs`), and never call paid APIs: provider HTTP is mocked, and the demo providers produce the media.

### Against Postgres

Run against a throwaway database:

```bash
createdb b2c_test
```

```bash
psql b2c_test -f supabase/local/00_supabase_shim.sql
```

```bash
for f in supabase/migrations/*.sql; do psql b2c_test -f "$f"; done
```

```bash
cd backend && TEST_DATABASE_URL=postgresql://postgres@localhost/b2c_test .venv/bin/python -m pytest -q
```

## Browser end-to-end journey

Start the backend with the worker in-process and an admin email:

```bash
cd backend && RUN_WORKER_IN_API=true ADMIN_EMAILS=admin@example.com .venv/bin/uvicorn app.main:app --port 8000
```

Build and start the frontend:

```bash
cd frontend && npm run build && npm start
```

Run the journey (use an `ADMIN_EMAILS` address so the admin dashboard is checked too):

```bash
cd frontend && E2E_EMAIL=admin@example.com E2E_SHOTS=/tmp/shots npm run test:e2e
```

`e2e/journey.mjs` performs these steps:

1. Signs up.
2. Uploads `samples/elves_and_the_shoemaker.epub` with a rights declaration and waits for chapter extraction.
3. Opens the demo project and approves the analysis.
4. Generates a character reference portrait and approves the cast.
5. Saves a customization.
6. Writes and approves the screenplay.
7. Generates and approves the storyboard.
8. Reviews the estimate, accepts the cost and starts production.
9. Waits for the verified render.
10. Plays and seeks the video in the theatre.
11. Checks the dashboard and the admin dashboard.
12. Signs out, signs up as a second user, and asserts that user gets "Movie not found." for the first user's project.

`e2e/new-story.mjs` (`npm run test:e2e:story`) runs the same pipeline on a story with **no curated data**: `samples/robert_of_sicily.pdf`, a PDF without metadata. It asserts:

- the title and author are read from the page;
- the analysis names Robert, uses the text's own descriptions and keeps the original ending, with no demo-story data;
- a character voice and a narrator voice can be chosen;
- every storyboard frame is labelled "Demo placeholder" and lists the character references it used;
- the Usage panel shows every scene produced and 0 failures;
- the movie plays at close to the requested runtime;
- after signing out and back in, the project, movie and chosen voice are still there.

The backend counterpart is `tests/test_story_analysis.py`.

Sample books in all three formats live in `samples/`. Regenerate them with `backend/scripts/make_sample_books.py`.

## Real-provider end-to-end run (needs keys; costs money)

Not part of CI. With all three provider keys set on a running API:

```bash
cd backend && python scripts/real_run.py --api http://localhost:8000 --book ../samples/robert_of_sicily.pdf \
    --email you@example.com --password '...' --signup --runtime 60 --max-cost-usd 15 --yes
```

Without keys it refuses to start; with `--allow-demo` it runs the same steps on demo providers (free) and
exits 5 because the result is "Demo completed", not an AI production.

## Last recorded results

See the Status section of README.md.
