# Team memory

Lessons the SDLC agents learned on earlier changes. The `sdlc-lead` reads this file at the start of
each change and passes the relevant lines to its subagents. New entries arrive in the change's pull
request, so an entry exists only once a human has merged it. Edit it like any other file.

Format, one line per entry (the guard and CI check it):
`- [YYYY-MM-DD] (<change id or branch>) when <situation>: <lesson>`

Limits: at most 100 entries, at most 3 new per change, no
secrets. Retire entries that no longer hold; move rules every session needs into AGENTS.md.

## Entries
- [2026-12-02] (stock-web-app) when a service evicts cached entries by TTL or size cap: pin entries the spec says must stay cached (e.g. the current ISO week's weekly report) and test eviction against every cache index, not just the job table.
- [2026-12-02] (stock-web-app) when validating user text against an ASCII-only rule: validate the raw trimmed input with `re.ASCII` before `.upper()`/normalising, because `"ß".upper()` is `"SS"`; keep backend and frontend rules identical.
- [2026-12-02] (stock-web-app) when redirecting an unauthenticated user (e.g. `RequireAuth` to `/login`): carry the `error` query param through, and test the whole redirect chain, not just the destination page.
- [2026-12-07] (admin-page) when a FastAPI endpoint must answer 401/403 before it validates its JSON body: a declared body model is parsed before dependencies run (malformed JSON gives 422 first), so read and validate the body inside a dependency that depends on the auth dependency (`json_body` in `backend/midas_web/core/admin.py`) and test malformed bodies for signed-out and non-admin callers.
- [2026-12-07] (admin-page) when validating text that ends up in a PostgreSQL column or index: reject NUL, lone surrogates (not UTF-8 encodable) and over-length input (254 chars for an email) in the validator itself, or the insert raises and the API answers 500 instead of 422; apply the same check to lookups so an odd value is NOT_FOUND, not a 500.
- [2026-12-07] (admin-page) when a frontend `handleApiError` reacts to a status and code (e.g. 403 `FORBIDDEN`): other endpoints reuse the same code (`DELETE /api/reports/{id}`), so scope the reaction to the request path (`ApiError.path` starts with `/api/admin/`) and test an unrelated 403 leaves the state alone.
