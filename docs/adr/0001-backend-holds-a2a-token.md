# 0001: Backend-for-frontend holds the A2A token and the session

Status: accepted

The midas A2A server spends model tokens per run and is protected by one shared bearer token.
The browser talks only to `midas_web` (FastAPI). `midas_web` authenticates users with Google OIDC,
keeps a signed HttpOnly session cookie, and calls the A2A server with `MIDAS_A2A_TOKEN`. The token
never reaches the browser. Hard to reverse: clients, tests and deployment all assume this boundary.

Consequence: jobs and the weekly cache live in the backend process (in memory); a restart drops them,
and the agent's own per-`(as_of, company)` reuse makes a repeat request cheap.
