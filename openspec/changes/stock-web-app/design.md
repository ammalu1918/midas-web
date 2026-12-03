## Context
`~/midas` serves A2A 0.3 (JSON-RPC over HTTP) on `127.0.0.1:9999`: `message/send` (no `skill` field;
tickers present selects `ticker-analysis`), `tasks/get`, `tasks/cancel`. Runs take minutes; one task
runs at a time; tasks live in memory only. This repo (`midas-web`) is empty. ADR 0001 records the boundary.

## Decisions
- **Stack**: backend Python 3.12 + FastAPI + httpx + authlib (OIDC) + Starlette SessionMiddleware
  (signed cookie); tests pytest + pytest-asyncio; `uv`, ruff, mypy as in midas. Frontend React 18 + Vite +
  TypeScript, react-router, react-markdown (no raw HTML), vitest + testing-library + msw.
- **Layout**: `backend/midas_web/{config,auth,a2a_client,jobs,api,main}.py`, `backend/tests/`,
  `frontend/src/{api,pages,components}`. In production the backend serves `frontend/dist`; in dev Vite proxies `/api` and `/auth`.
- **Seams (deep modules)**:
  - `A2AClient` (`a2a_client.py`): `submit_top_picks(as_of, shortlist)`, `submit_ticker(symbol)`, `get_task(id)` ->
    a small `AgentTask{state, markdown|None, message|None}`. Hides JSON-RPC, bearer header, artifact parsing, timeouts.
    Tests inject an httpx `MockTransport` or a fake Starlette A2A app.
  - `JobService` (`jobs.py`): owns jobs, the week cache, per-user active-ticker limit. API handlers call only it.
  - `OidcVerifier` protocol (`auth.py`): real = authlib/Google; tests inject a fake returning claims.
- **Public API** (JSON, camelCase, one error shape `{"error": {"code", "message"}}`):
  - `GET /auth/login` -> redirect to Google; `GET /auth/callback`; `POST /auth/logout`
  - `GET /api/me` -> `{email}`; `GET /api/health` (open)
  - `POST /api/reports/weekly` -> 202 `Job`; `POST /api/reports/ticker {ticker}` -> 202 `Job`
  - `GET /api/jobs/{id}` -> `Job{id, kind, status: queued|running|completed|rejected|failed|canceled, report?{markdown}, message?}`
  - Jobs are only visible to their creator (weekly jobs to any signed-in user). Unknown/other's id -> 404.
- **State mapping**: A2A submitted->queued, working->running, others 1:1. The backend polls A2A on `GET /api/jobs/{id}`
  (lazy, no background thread); frontend polls the job every 3 s.
- **Weekly key**: Monday of the ISO week in UTC; cache `{week -> job}`; a `failed` job is not reused.
- **Config (env, validated at startup, never logged)**: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
  `MIDAS_WEB_SESSION_SECRET`, `MIDAS_WEB_ALLOWED_EMAILS` (comma list, case-insensitive), `MIDAS_A2A_URL`
  (default `http://127.0.0.1:9999/`), `MIDAS_A2A_TOKEN` (optional), `MIDAS_WEB_BASE_URL`.
- **Security**: PKCE + state + nonce; require `email_verified`; cookie HttpOnly, SameSite=Lax, Secure when base URL is https;
  CSRF via required `X-Requested-With` header on POST; ticker rule: 1-8 chars, ASCII letters, at most one inner `.` (not first or last);
  errors never include the token, A2A URL or stack traces; markdown rendered without raw HTML.

## Risks / trade-offs
- In-memory jobs vanish on restart (accepted, ADR 0001). A2A runs one task at a time, so queued jobs can wait minutes.
- The agent only reads its stored data; a Monday `as_of` may have no fresh data. The report states what the agent returns; not our concern here.
- Any allowlisted user can spend tokens; mitigated by the weekly cache and the one-active-ticker-job limit.

## Open questions
- Is Monday the right `as_of` for "this week"? (Assumption in proposal.)
