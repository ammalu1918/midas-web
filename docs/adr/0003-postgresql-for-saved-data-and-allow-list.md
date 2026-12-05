# 0003: Saved data and the allow list live in PostgreSQL

Status: accepted. Supersedes 0002.

Who may sign in has to change without editing configuration and restarting, and the data should sit in
a server database. PostgreSQL holds the allow list, reports, watchlists and cached prices, reached
with `psycopg` and a small pool, without an ORM. The list is read on every request and nobody is
authorised when it cannot be read. It is managed by command: whoever can run it already controls the
database. The midas DuckDB store is unchanged.

Consequences: a PostgreSQL server must run for the app and its tests (Docker Compose locally); a
database outage makes the app unusable, apart from its health check; calls from background code wait
a few seconds during an outage. Jobs are still held in memory, so one app instance remains the limit.
