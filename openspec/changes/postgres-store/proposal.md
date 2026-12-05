## Why
Saved data lives in a SQLite file and the sign-in allow list in an environment variable, so changing
who may use the app means editing configuration and restarting.

## What Changes
- PostgreSQL replaces SQLite for reports, watchlists and cached prices.
- The allow list is stored in the database and managed with a command. Adding or removing a person
  takes effect on their next request, without a restart.
- A one-time command copies the existing SQLite data and the current allow list into PostgreSQL.
- A Compose file runs PostgreSQL locally for the app and the tests.

## Capabilities
- New: `data-storage`.
- Changed: `auth`.

## Impact
- **Breaking:** the app needs a running PostgreSQL and `MIDAS_WEB_DATABASE_URL`.
  `MIDAS_WEB_ALLOWED_EMAILS` and `MIDAS_WEB_DB` are no longer read by the app.
- Tests and the build pipeline need a running PostgreSQL.
- New dependency: `psycopg` with its connection pool.
- Touches sign-in and database schema, both high-risk paths.

## Out of scope
An admin page, roles, hosting or backups of PostgreSQL, running several app instances (jobs are still
held in memory), and the agent's DuckDB store.
