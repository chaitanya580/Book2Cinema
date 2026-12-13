# Book2Cinema frontend

Next.js 16 App Router app. See the repository [README](../README.md) for the full picture.

```bash
npm install
```

```bash
cp .env.example .env.local   # public values only; NEXT_PUBLIC_API_URL points at the FastAPI backend
```

```bash
npm run dev        # http://localhost:3000
```

| Script | Purpose |
|---|---|
| `npm run build` / `npm start` | Production build and serve |
| `npm test` | Vitest unit and component tests |
| `npm run typecheck`, `npm run lint` | TypeScript and ESLint |
| `npm run test:e2e` | Playwright journey against running servers (see ../TESTING.md) |

Layout:
- `src/app/(site)`: public legal and copyright pages.
- `src/app/(auth)`: sign-in flows.
- `src/app/(app)`: the authenticated studio (dashboard, upload, project pipeline, theatre, profile, admin).
- `src/lib`: API client, auth abstraction (local or Supabase), hooks and types.
- `src/components`: UI primitives and the project shell.
