## Why
The midas stock agent is reachable only through its A2A server (localhost, bearer token). People need a
web app: sign in with Google, read the weekly top-10 report, and ask for a report on one ticker.

## What Changes
- New FastAPI backend (`midas_web`) that authenticates users with Google sign-in, enforces an email
  allowlist, and routes report requests to the midas A2A server (`top-picks`, `ticker-analysis`).
- New React/Vite frontend: login, weekly top-10 page, ticker report page.
- The A2A bearer token stays server-side; the browser never sees it.

## Capabilities
- New: `auth`, `weekly-report`, `ticker-report`.

## Out of scope
Ingesting data, changing the agent, paper-order views, streaming, multi-user history or saved reports,
email delivery or scheduling of the weekly report, roles beyond allowlisted/not, TLS termination.

## Assumptions (change if wrong)
- "Weekly" = as_of is the Monday of the current ISO week (UTC); one report per week is cached.
- "Top 10" = `top-picks` with `shortlist=10`, `team` left to the agent's default.
- "Gmail" = Google OIDC sign-in; only emails in `MIDAS_WEB_ALLOWED_EMAILS` get in.
