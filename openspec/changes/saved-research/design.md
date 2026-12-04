# Design

## Decisions
1. **Storage: SQLite** through Python's `sqlite3`, at `MIDAS_WEB_DB` (default `backend/data/midas_web.db`,
   git-ignored). No new database server or ORM. Schema version kept in `PRAGMA user_version`. See ADR 0002.
2. **Saving reports:** a backend task polls unfinished jobs (every 15 s) so completion is saved without a
   browser. A job interrupted by a restart is lost, as today. A failed status check does not fail a job,
   since the agent is probably still working; only checks failing for 5 minutes do. A saved weekly
   report is served again after a restart instead of being re-run.
3. **Orders data:** the A2A client also reads the `paper-orders` artifact and stores it with the report.
   Picks, comparison and track record use that data; the markdown is never parsed.
4. **Prices:** the backend calls Polygon directly, the vendor midas already uses. A price lookup needs no
   agent or model call. Closes are fetched with `adjusted=true` for both entry and latest dates, so splits
   do not distort returns. SPY stands in for the S&P 500; when picks have different entry dates, SPY is
   measured over each and averaged by pick weight.
5. **API:** `GET /api/reports`, `GET|DELETE /api/reports/{id}`, `GET|POST /api/watchlist`,
   `DELETE /api/watchlist/{symbol}`, `GET /api/track-record`; `POST /api/reports/weekly` takes an optional
   `{shortlist, team}`. State-changing calls keep the session and CSRF checks.
6. **UI:** new sidebar pages History, Watchlist and Track record; settings sit on the weekly page.

## Dependencies on the midas repository
Two problems in midas are fixed by a separate patch there, which must be applied first:
- Saved research is keyed by research mode, so a team run no longer reuses single-analyst results.
- The `paper-orders` artifact holds only that run's orders.

The patch also adds an optional `record_orders` request field. `midas_web` sends `record_orders: false`
for weekly runs with non-default settings, so they do not overwrite the week's paper orders, and omits
the field otherwise. An unpatched agent rejects the unknown field, so those runs fail visibly.
Track record uses each week's first default-settings report.

## Risks
- Polygon plan limits and terms are not verified; caching reduces calls.
- Stored data includes users' emails and symbols; the database file needs the same care as `.env`.
- Returns exclude dividends, costs and stop-loss exits, so they are not a trading result. The page says so.

## Rollback
Revert the merge; the database file can be deleted. The A2A change is additive.

## Delivery order
History, then watchlist, then settings, then track record. Each is usable on its own.
