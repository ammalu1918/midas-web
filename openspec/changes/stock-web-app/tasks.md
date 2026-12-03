<!-- sdlc-track: major -->
## 1. Backend foundation
- [x] 1.1 Scaffold `backend/` (pyproject with uv, ruff, mypy, pytest), `midas_web/config.py` validating env; `GET /api/health`. Files: `backend/pyproject.toml`, `backend/midas_web/{__init__,config,main}.py`, `backend/tests/test_health.py`. Proves: startup fails clearly on missing config; health open.
- [x] 1.2 `A2AClient` with `submit_top_picks`, `submit_ticker`, `get_task`, bearer header, artifact parsing, error mapping. Files: `backend/midas_web/a2a_client.py`, `backend/tests/test_a2a_client.py` (httpx MockTransport). Proves: request shape (`shortlist: 10`, `tickers: ["AAPL"]`), "Agent unavailable or failed".

## 2. Authentication
- [x] 2.1 Google OIDC login/callback/logout, allowlist, session cookie, `OidcVerifier` seam. Files: `backend/midas_web/auth.py`, `backend/tests/test_auth.py`. Proves: Successful sign-in, Email not on the allowlist, Unverified email or bad state, Logout.
- [x] 2.2 Session + CSRF dependency and consistent error shape on `/api/*`. Files: `backend/midas_web/api.py` (deps only), `backend/tests/test_protection.py`. Proves: Unauthenticated call, Missing CSRF header.

## 3. Report routing
- [x] 3.1 `JobService` (job state mapping, weekly cache by ISO-week Monday, per-user ticker limit, ownership). Files: `backend/midas_web/jobs.py`, `backend/tests/test_jobs.py`. Proves: Cached per week, Concurrency limit, Job completes/rejected mapping.
- [x] 3.2 Report endpoints `POST /api/reports/weekly`, `POST /api/reports/ticker`, `GET /api/jobs/{id}` with ticker validation. Files: `backend/midas_web/api.py`, `backend/tests/test_reports_api.py` (fake A2A app). Proves: Request starts a job, Job completes, Valid/Invalid ticker, Ticker not in universe, Agent unavailable or failed.
- [x] 3.3 `main.py` wires app, serves `frontend/dist` if present. Files: `backend/midas_web/main.py`, `backend/tests/test_app_wiring.py`.

## 4. Frontend
- [x] 4.1 Scaffold Vite React TS, api client (`X-Requested-With`, error shape), auth context, login page, route guard, vitest+msw. Files: `frontend/**`. Proves: signed-out user sees Sign in with Google; 401 redirects to login; `?error=not_allowed` message.
- [x] 4.2 Weekly report page with job polling and safe markdown rendering. Files: `frontend/src/pages/Weekly.tsx`, `frontend/src/components/Report.tsx`, tests. Proves: Weekly report page (progress, render, no raw HTML).
- [x] 4.3 Ticker page with client-side validation and job polling. Files: `frontend/src/pages/Ticker.tsx`, tests. Proves: Ticker report page, Invalid ticker inline error.

## 5. Delivery
- [x] 5.1 README (env vars, Google OAuth client setup, run dev/prod against `scripts/serve_a2a.py`), `.env.example` without secrets, and an end-to-end smoke test with fake A2A + fake OIDC. Files: `README.md`, `backend/.env.example`, `backend/tests/test_e2e_smoke.py`.
