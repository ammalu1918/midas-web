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
