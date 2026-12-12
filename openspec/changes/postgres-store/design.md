# Design

## Current state (2026-12-05)
- One SQLite file at schema version 5: 6 reports, 4 watchlist rows, 3 price series.
- The allow list is read once at startup and checked on every request.
- This machine has PostgreSQL client tools and Docker Desktop (not running), and no PostgreSQL server.

## Decisions
1. **Local server:** `docker-compose.yml` with a pinned PostgreSQL 18 image, a named volume, and the
   port bound to 127.0.0.1 only. The password comes from an untracked environment file.
2. **Access:** `psycopg` 3 with a small pool, synchronous as the current store is. No ORM.
3. **Schema:** numbered migrations recorded in a `schema_version` table, applied in a transaction
   under an advisory lock. A newer schema than the code supports stops startup.
4. **Types:** `timestamptz` (session in UTC), `date` and `boolean`. JSON stays in text columns so saved
   content is returned unchanged.
5. **NUL characters,** which PostgreSQL text cannot hold, are removed from agent text before saving.
6. **Watchlist limit:** an advisory lock per owner, since concurrent inserts could otherwise both pass
   the limit.
7. **Allow list:** table `allowed_users` (lower-case email, added time). Checked at sign-in and on
   every request; no caching.
8. **Management:** `python -m midas_web.core.users add|remove|list`. Whoever can run it already controls the
   database, so it adds no new access path.
9. **Failing closed:** if the database cannot be reached, nobody is authorised; requests get 503 and
   no email is logged. `/api/health` still answers.
10. **Import:** `python -m midas_web.core.import_sqlite <file>` reads the SQLite file read-only, requires
    empty report, watchlist and price tables, copies everything in one transaction and takes the allow list from
    `MIDAS_WEB_ALLOWED_EMAILS`. It is the only remaining SQLite code.
11. **Empty list:** startup succeeds with a warning that nobody can sign in. The environment variable is
    never used to refill it.
12. **Tests** use a real PostgreSQL (a second, throwaway Compose server), fresh schemas per test, and
    fail rather than skip without it.

## Decisions for the owner
- PostgreSQL in Docker (proposed) or installed with Homebrew.
- Managing the allow list by command (proposed) or also with an admin page, which needs an
  administrator role.

## Rollback
Revert the merge and restore the old environment variables. The SQLite file is left untouched, so
reports saved after the switch are not in it.
