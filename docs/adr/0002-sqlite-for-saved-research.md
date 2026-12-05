# 0002: Saved research lives in a local SQLite file

Status: superseded by 0003

`midas_web` runs as a single process for a small allow-listed group. Reports, watchlists and cached prices
are stored in one SQLite file owned by the backend, separate from the midas DuckDB store, which the agent
holds open as its only writer.

Consequence: no extra service to run; more than one backend instance would need a shared database and a
data migration.
